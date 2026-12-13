//! Analyzer 1 of the W7 column-level lineage spike (../README.md).
//!
//! Reads `{"sql", "tables", "macros"}` as JSON on stdin, plans the query with
//! DataFusion's SQL planner (sqlparser's DuckDB dialect, no optimizer) and
//! walks the logical plan. Prints `{"status", "message", "columns"}`.
//!
//! DuckDB scalar functions that DataFusion does not have are planned as
//! generic stubs that return the type of their first argument; a column that
//! goes through one is "conservative". User-defined DuckDB macros are
//! "unresolved", as in the project's own IR. A call of a name that is neither
//! a DataFusion function nor a DuckDB scalar function (such as DuckDB's
//! `COLUMNS(...)`, which is syntax) may change the result's shape, so the
//! whole statement is "unresolved".
//!
//! When planning fails, it is tried once more with DataFusion's own scalar
//! functions made lenient: any arguments, and a return type of `Null` where
//! the function rejects them (lineage needs the arguments, not the type).

use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::io::Read;
use std::sync::Arc;

use datafusion_common::arrow::datatypes::{
    DataType, Field, FieldRef, Fields, Schema, SchemaRef, TimeUnit,
};
use datafusion_common::config::ConfigOptions;
use datafusion_common::tree_node::{TreeNode, TreeNodeRecursion};
use datafusion_common::{Column, DFSchema, DataFusionError, Result, TableReference};
use datafusion_expr::expr::{AggregateFunction, Exists, InSubquery, SetComparison};
use datafusion_expr::logical_plan::builder::LogicalTableSource;
use datafusion_expr::planner::{ContextProvider, ExprPlanner};
use datafusion_expr::{
    AggregateUDF, ColumnarValue, Distinct, Expr, HigherOrderUDF, JoinConstraint, JoinType,
    LogicalPlan, ReturnFieldArgs, ScalarFunctionArgs, ScalarUDF, ScalarUDFImpl, Signature,
    TableSource, TypeSignature, Volatility, WindowUDF,
};
use datafusion_sql::parser::{DFParser, Statement};
use datafusion_sql::planner::{ParserOptions, SqlToRel};
use datafusion_sql::sqlparser::dialect::DuckDbDialect;
use serde::{Deserialize, Serialize};

const VERSION: &str = "datafusion 56.0.0 (sqlparser 0.63.0)";

#[derive(Deserialize)]
struct Input {
    sql: String,
    tables: BTreeMap<String, Vec<(String, String)>>,
    macros: BTreeSet<String>,
    /// DuckDB's scalar functions (built-in and user-defined).
    functions: BTreeSet<String>,
}

#[derive(Serialize)]
struct Output {
    version: &'static str,
    status: &'static str,
    message: String,
    columns: Vec<OutColumn>,
}

#[derive(Serialize)]
struct OutColumn {
    name: String,
    value: BTreeSet<String>,
    control: BTreeSet<String>,
    kind: &'static str,
}

// -- DuckDB column types as Arrow types ---------------------------------------

fn split_top(s: &str) -> Vec<String> {
    let (mut out, mut part, mut depth) = (Vec::new(), String::new(), 0);
    for ch in s.chars() {
        match ch {
            ',' if depth == 0 => out.push(std::mem::take(&mut part)),
            '(' => depth += 1,
            ')' => depth -= 1,
            _ => {}
        }
        if ch != ',' || depth != 0 {
            part.push(ch);
        }
    }
    out.push(part);
    out.into_iter().map(|p| p.trim().to_string()).collect()
}

fn arrow_type(t: &str) -> Result<DataType> {
    let t = t.trim().to_lowercase();
    if let Some(inner) = t.strip_suffix("[]") {
        return Ok(DataType::List(Arc::new(Field::new_list_field(
            arrow_type(inner)?,
            true,
        ))));
    }
    if let Some(body) = t.strip_prefix("struct(").and_then(|b| b.strip_suffix(')')) {
        let mut fields = Vec::new();
        for f in split_top(body) {
            let (name, ty) = f.split_once(' ').unwrap_or((&f, "varchar"));
            fields.push(Field::new(name, arrow_type(ty)?, true));
        }
        return Ok(DataType::Struct(Fields::from(fields)));
    }
    if let Some(ps) = t.strip_prefix("decimal(").and_then(|b| b.strip_suffix(')')) {
        let (p, s) = ps.split_once(',').unwrap_or((ps, "0"));
        let p: u8 = p
            .trim()
            .parse()
            .map_err(|e| DataFusionError::Plan(format!("{e}")))?;
        let s: i8 = s
            .trim()
            .parse()
            .map_err(|e| DataFusionError::Plan(format!("{e}")))?;
        return Ok(DataType::Decimal128(p, s));
    }
    Ok(match t.as_str() {
        "varchar" | "json" | "text" => DataType::Utf8,
        "bigint" => DataType::Int64,
        "integer" | "int" => DataType::Int32,
        "double" => DataType::Float64,
        "boolean" => DataType::Boolean,
        "date" => DataType::Date32,
        "timestamp" => DataType::Timestamp(TimeUnit::Microsecond, None),
        "timestamptz" => DataType::Timestamp(TimeUnit::Microsecond, Some("UTC".into())),
        other => return Err(DataFusionError::Plan(format!("type {other}"))),
    })
}

// -- stubs for functions DataFusion does not have -------------------------------

#[derive(Debug, PartialEq, Eq, Hash)]
struct Stub {
    name: String,
    signature: Signature,
}

impl ScalarUDFImpl for Stub {
    fn name(&self) -> &str {
        &self.name
    }
    fn signature(&self) -> &Signature {
        &self.signature
    }
    fn return_type(&self, args: &[DataType]) -> Result<DataType> {
        Ok(args.first().cloned().unwrap_or(DataType::Null))
    }
    fn invoke_with_args(&self, _: ScalarFunctionArgs) -> Result<ColumnarValue> {
        Err(DataFusionError::NotImplemented(format!(
            "stub {}",
            self.name
        )))
    }
}

/// One of DataFusion's own scalar functions, for the second planning attempt.
#[derive(Debug, PartialEq, Eq, Hash)]
struct Lenient {
    inner: Arc<ScalarUDF>,
    signature: Signature,
}

impl ScalarUDFImpl for Lenient {
    fn name(&self) -> &str {
        self.inner.name()
    }
    fn aliases(&self) -> &[String] {
        self.inner.aliases()
    }
    fn signature(&self) -> &Signature {
        &self.signature
    }
    fn return_type(&self, args: &[DataType]) -> Result<DataType> {
        Ok(self.inner.return_type(args).unwrap_or(DataType::Null))
    }
    fn return_field_from_args(&self, args: ReturnFieldArgs) -> Result<FieldRef> {
        Ok(self
            .inner
            .return_field_from_args(args)
            .unwrap_or_else(|_| Arc::new(Field::new(self.name(), DataType::Null, true))))
    }
    fn invoke_with_args(&self, _: ScalarFunctionArgs) -> Result<ColumnarValue> {
        Err(DataFusionError::NotImplemented(format!(
            "lenient {}",
            self.name()
        )))
    }
}

fn any_arguments() -> Signature {
    Signature::one_of(
        vec![TypeSignature::VariadicAny, TypeSignature::Nullary],
        Volatility::Immutable,
    )
}

// -- the context provider -------------------------------------------------------

struct Provider {
    tables: HashMap<String, SchemaRef>,
    scalars: HashMap<String, Arc<ScalarUDF>>,
    higher: HashMap<String, Arc<HigherOrderUDF>>,
    aggregates: HashMap<String, Arc<AggregateUDF>>,
    windows: HashMap<String, Arc<WindowUDF>>,
    planners: Vec<Arc<dyn ExprPlanner>>,
    duckdb_functions: BTreeSet<String>,
    lenient: bool,
    stubs: RefCell<BTreeSet<String>>,
    unknown: RefCell<BTreeSet<String>>,
    options: ConfigOptions,
}

fn by_name<T: ?Sized>(
    items: Vec<Arc<T>>,
    names: impl Fn(&T) -> Vec<String>,
) -> HashMap<String, Arc<T>> {
    let mut out = HashMap::new();
    for item in items {
        for n in names(&item) {
            out.insert(n.to_lowercase(), Arc::clone(&item));
        }
    }
    out
}

impl Provider {
    fn new(input: &Input, lenient: bool) -> Result<Self> {
        let mut tables = HashMap::new();
        for (name, cols) in &input.tables {
            let fields = cols
                .iter()
                .map(|(c, t)| Ok(Field::new(c, arrow_type(t)?, true)))
                .collect::<Result<Vec<_>>>()?;
            tables.insert(name.to_lowercase(), Arc::new(Schema::new(fields)));
        }
        let mut scalars = datafusion_functions::all_default_functions();
        scalars.extend(datafusion_functions_nested::all_default_nested_functions());
        let names = |f: &ScalarUDF| [vec![f.name().to_string()], f.aliases().to_vec()].concat();
        Ok(Provider {
            tables,
            scalars: by_name(scalars, names),
            higher: by_name(
                datafusion_functions_nested::all_default_higher_order_functions(),
                |f: &HigherOrderUDF| [vec![f.name().to_string()], f.aliases().to_vec()].concat(),
            ),
            aggregates: by_name(
                datafusion_functions_aggregate::all_default_aggregate_functions(),
                |f: &AggregateUDF| [vec![f.name().to_string()], f.aliases().to_vec()].concat(),
            ),
            windows: by_name(
                datafusion_functions_window::all_default_window_functions(),
                |f: &WindowUDF| [vec![f.name().to_string()], f.aliases().to_vec()].concat(),
            ),
            planners: vec![
                Arc::new(datafusion_functions_nested::planner::NestedFunctionPlanner),
                Arc::new(datafusion_functions_nested::planner::FieldAccessPlanner),
                Arc::new(datafusion_functions::core::planner::CoreFunctionPlanner::default()),
                Arc::new(datafusion_functions::datetime::planner::DatetimeFunctionPlanner),
                Arc::new(datafusion_functions::unicode::planner::UnicodeFunctionPlanner),
                Arc::new(datafusion_functions_aggregate::planner::AggregateFunctionPlanner),
                Arc::new(datafusion_functions_window::planner::WindowFunctionPlanner),
            ],
            duckdb_functions: input.functions.union(&input.macros).cloned().collect(),
            lenient,
            stubs: RefCell::new(BTreeSet::new()),
            unknown: RefCell::new(BTreeSet::new()),
            options: ConfigOptions::default(),
        })
    }
}

impl ContextProvider for Provider {
    fn get_table_source(&self, name: TableReference) -> Result<Arc<dyn TableSource>> {
        let key = name.to_string().to_lowercase();
        match self.tables.get(&key) {
            Some(schema) => Ok(Arc::new(LogicalTableSource::new(Arc::clone(schema)))),
            None => Err(DataFusionError::Plan(format!("table {key} not found"))),
        }
    }
    fn create_cte_work_table(
        &self,
        _name: &str,
        schema: SchemaRef,
    ) -> Result<Arc<dyn TableSource>> {
        Ok(Arc::new(LogicalTableSource::new(schema)))
    }
    fn get_expr_planners(&self) -> &[Arc<dyn ExprPlanner>] {
        &self.planners
    }
    fn get_function_meta(&self, name: &str) -> Option<Arc<ScalarUDF>> {
        let key = name.to_lowercase();
        // SqlToRel plans these itself, after asking for a function of that name.
        if key == "unnest" || key == "unnest_outer" {
            return None;
        }
        if let Some(f) = self.scalars.get(&key) {
            if self.lenient {
                return Some(Arc::new(ScalarUDF::new_from_impl(Lenient {
                    inner: Arc::clone(f),
                    signature: any_arguments(),
                })));
            }
            return Some(Arc::clone(f));
        }
        if self.aggregates.contains_key(&key)
            || self.windows.contains_key(&key)
            || self.higher.contains_key(&key)
        {
            return None;
        }
        if !self.duckdb_functions.contains(&key) {
            self.unknown.borrow_mut().insert(key.clone());
        }
        self.stubs.borrow_mut().insert(key.clone());
        Some(Arc::new(ScalarUDF::new_from_impl(Stub {
            name: key,
            signature: any_arguments(),
        })))
    }
    fn get_higher_order_meta(&self, name: &str) -> Option<Arc<HigherOrderUDF>> {
        self.higher.get(&name.to_lowercase()).cloned()
    }
    fn get_aggregate_meta(&self, name: &str) -> Option<Arc<AggregateUDF>> {
        self.aggregates.get(&name.to_lowercase()).cloned()
    }
    fn get_window_meta(&self, name: &str) -> Option<Arc<WindowUDF>> {
        self.windows.get(&name.to_lowercase()).cloned()
    }
    fn get_variable_type(&self, _: &[String]) -> Option<DataType> {
        None
    }
    fn options(&self) -> &ConfigOptions {
        &self.options
    }
    fn udf_names(&self) -> Vec<String> {
        self.scalars.keys().cloned().collect()
    }
    fn higher_order_function_names(&self) -> Vec<String> {
        self.higher.keys().cloned().collect()
    }
    fn udaf_names(&self) -> Vec<String> {
        self.aggregates.keys().cloned().collect()
    }
    fn udwf_names(&self) -> Vec<String> {
        self.windows.keys().cloned().collect()
    }
}

// -- lineage over the logical plan ----------------------------------------------

// Kinds, ordered by strength; the default (0) is exact.
const CONSERVATIVE: u8 = 1;
const UNRESOLVED: u8 = 2;

#[derive(Clone, Default, PartialEq, Debug)]
struct Col {
    value: BTreeSet<String>,
    control: BTreeSet<String>,
    kind: u8,
}

impl Col {
    fn add(&mut self, other: &Col) {
        self.value.extend(other.value.iter().cloned());
        self.control.extend(other.control.iter().cloned());
        self.kind = self.kind.max(other.kind);
    }
    /// As control: everything this column depends on.
    fn deps(&self) -> Col {
        let mut control = self.value.clone();
        control.extend(self.control.iter().cloned());
        Col {
            value: BTreeSet::new(),
            control,
            kind: self.kind,
        }
    }
}

#[derive(Clone, PartialEq, Debug)]
struct Out {
    cols: Vec<Col>,
    rows: Col,
}

type Scope = (Arc<DFSchema>, Vec<Col>);

struct Walker<'a> {
    stubs: &'a BTreeSet<String>,
    macros: &'a BTreeSet<String>,
    ctes: HashMap<String, Out>,
    outer: Vec<Scope>,
}

fn unsupported(what: String) -> DataFusionError {
    DataFusionError::NotImplemented(what)
}

fn lookup(scopes: &[&Scope], c: &Column) -> Result<Col> {
    for (schema, cols) in scopes {
        if let Ok(i) = schema.index_of_column(c) {
            return Ok(cols[i].clone());
        }
    }
    Err(unsupported(format!("column {c} not found")))
}

impl Walker<'_> {
    fn expr(&mut self, e: &Expr, scopes: &[&Scope]) -> Result<Col> {
        let mut out = Col::default();
        e.apply(|node| {
            match node {
                Expr::Column(c) => out.add(&lookup(scopes, c)?),
                Expr::OuterReferenceColumn(_, c) => {
                    let outer: Vec<&Scope> = self.outer.iter().rev().collect();
                    out.add(&lookup(&outer, c)?);
                }
                Expr::ScalarFunction(f) => {
                    let name = f.func.name().to_lowercase();
                    if self.macros.contains(&name) {
                        out.kind = UNRESOLVED;
                    } else if self.stubs.contains(&name) {
                        out.kind = out.kind.max(CONSERVATIVE);
                    }
                }
                Expr::AggregateFunction(AggregateFunction { params, .. }) => {
                    for a in &params.args {
                        out.add(&self.expr(a, scopes)?);
                    }
                    for s in &params.order_by {
                        out.add(&self.expr(&s.expr, scopes)?);
                    }
                    if let Some(f) = &params.filter {
                        out.add(&self.expr(f, scopes)?.deps());
                    }
                    return Ok(TreeNodeRecursion::Jump);
                }
                Expr::ScalarSubquery(sq) => {
                    out.add(&self.subquery(&sq.subquery, scopes)?);
                    return Ok(TreeNodeRecursion::Jump);
                }
                Expr::Exists(Exists { subquery, .. }) => {
                    out.add(&self.subquery(&subquery.subquery, scopes)?);
                    return Ok(TreeNodeRecursion::Jump);
                }
                Expr::InSubquery(InSubquery { expr, subquery, .. })
                | Expr::SetComparison(SetComparison { expr, subquery, .. }) => {
                    out.add(&self.expr(expr, scopes)?);
                    out.add(&self.subquery(&subquery.subquery, scopes)?);
                    return Ok(TreeNodeRecursion::Jump);
                }
                Expr::GroupingSet(_) => return Err(unsupported("grouping sets".into())),
                _ => {}
            }
            Ok(TreeNodeRecursion::Continue)
        })?;
        Ok(out)
    }

    /// A subquery in an expression: its columns' sources are values, the
    /// sources that select its rows are control.
    fn subquery(&mut self, plan: &LogicalPlan, scopes: &[&Scope]) -> Result<Col> {
        self.outer.push(scopes[0].clone());
        let result = self.plan(plan);
        self.outer.pop();
        let out = result?;
        let mut col = out.rows.clone();
        for c in &out.cols {
            col.add(c);
        }
        Ok(col)
    }

    fn exprs(&mut self, es: &[Expr], scope: &Scope) -> Result<Vec<Col>> {
        es.iter().map(|e| self.expr(e, &[scope])).collect()
    }

    fn plan(&mut self, p: &LogicalPlan) -> Result<Out> {
        let input = |w: &mut Self, i: &Arc<LogicalPlan>| -> Result<(Out, Scope)> {
            let out = w.plan(i)?;
            let scope = (Arc::clone(i.schema()), out.cols.clone());
            Ok((out, scope))
        };
        Ok(match p {
            LogicalPlan::Projection(pr) => {
                let (src, scope) = input(self, &pr.input)?;
                Out {
                    cols: self.exprs(&pr.expr, &scope)?,
                    rows: src.rows,
                }
            }
            LogicalPlan::Filter(f) => {
                let (mut src, scope) = input(self, &f.input)?;
                src.rows.add(&self.expr(&f.predicate, &[&scope])?.deps());
                src
            }
            LogicalPlan::Window(w) => {
                let (mut src, scope) = input(self, &w.input)?;
                src.cols.extend(self.exprs(&w.window_expr, &scope)?);
                src
            }
            LogicalPlan::Aggregate(a) => {
                let (mut src, scope) = input(self, &a.input)?;
                let groups = self.exprs(&a.group_expr, &scope)?;
                for g in &groups {
                    src.rows.add(&g.deps());
                }
                let mut cols = groups;
                cols.extend(self.exprs(&a.aggr_expr, &scope)?);
                Out {
                    cols,
                    rows: src.rows,
                }
            }
            LogicalPlan::Sort(s) => self.plan(&s.input)?,
            LogicalPlan::Limit(l) => self.plan(&l.input)?,
            LogicalPlan::Repartition(r) => self.plan(&r.input)?,
            LogicalPlan::SubqueryAlias(sa) => self.plan(&sa.input)?,
            LogicalPlan::Subquery(sq) => self.plan(&sq.subquery)?,
            LogicalPlan::Join(j) => {
                let (mut left, ls) = input(self, &j.left)?;
                let (mut right, rs) = input(self, &j.right)?;
                // In DuckDB a USING key of a FULL or RIGHT join has the value
                // COALESCE(left key, right key); DataFusion's plan reads one
                // side. Both sides' keys get the sources of both.
                if j.join_constraint == JoinConstraint::Using
                    && matches!(j.join_type, JoinType::Full | JoinType::Right)
                {
                    for (l, r) in &j.on {
                        if let (Expr::Column(lc), Expr::Column(rc)) = (l, r) {
                            let li = ls.0.index_of_column(lc)?;
                            let ri = rs.0.index_of_column(rc)?;
                            let mut both = left.cols[li].clone();
                            both.add(&right.cols[ri]);
                            left.cols[li] = both.clone();
                            right.cols[ri] = both;
                        }
                    }
                }
                let mut cond = Col::default();
                for (l, r) in &j.on {
                    cond.add(&self.expr(l, &[&ls])?.deps());
                    cond.add(&self.expr(r, &[&rs])?.deps());
                }
                if let Some(f) = &j.filter {
                    cond.add(&self.expr(f, &[&ls, &rs])?.deps());
                }
                let mut rows = left.rows.clone();
                rows.add(&right.rows);
                rows.add(&cond);
                match j.join_type {
                    JoinType::Inner | JoinType::Left | JoinType::Right | JoinType::Full => Out {
                        cols: [left.cols, right.cols].concat(),
                        rows,
                    },
                    JoinType::LeftSemi | JoinType::LeftAnti => Out {
                        cols: left.cols,
                        rows,
                    },
                    JoinType::RightSemi | JoinType::RightAnti => Out {
                        cols: right.cols,
                        rows,
                    },
                    JoinType::LeftMark => {
                        let mut mark = right.rows.clone();
                        mark.add(&cond);
                        Out {
                            cols: [left.cols, vec![mark]].concat(),
                            rows: left.rows,
                        }
                    }
                    other => return Err(unsupported(format!("join type {other}"))),
                }
            }
            LogicalPlan::Union(u) => {
                let mut outs = Vec::new();
                for i in &u.inputs {
                    outs.push(self.plan(i)?);
                }
                let mut acc = outs[0].clone();
                for o in &outs[1..] {
                    for (a, b) in acc.cols.iter_mut().zip(&o.cols) {
                        a.add(b);
                    }
                    acc.rows.add(&o.rows);
                }
                acc
            }
            LogicalPlan::TableScan(t) => {
                let ids: Vec<usize> = match &t.projection {
                    Some(p) => p.clone(),
                    None => (0..t.source.schema().fields().len()).collect(),
                };
                if let Some(cte) = self.ctes.get(t.table_name.table()) {
                    return Ok(Out {
                        cols: ids.iter().map(|&i| cte.cols[i].clone()).collect(),
                        rows: cte.rows.clone(),
                    });
                }
                let table = t.table_name.to_string().to_lowercase();
                let schema = t.source.schema();
                let cols = ids
                    .iter()
                    .map(|&i| Col {
                        value: BTreeSet::from([format!(
                            "{table}.{}",
                            schema.field(i).name().to_lowercase()
                        )]),
                        ..Col::default()
                    })
                    .collect();
                Out {
                    cols,
                    rows: Col::default(),
                }
            }
            LogicalPlan::Distinct(Distinct::All(i)) => self.plan(i)?,
            LogicalPlan::Distinct(Distinct::On(d)) => {
                let (mut src, scope) = input(self, &d.input)?;
                for e in &d.on_expr {
                    src.rows.add(&self.expr(e, &[&scope])?.deps());
                }
                for s in d.sort_expr.iter().flatten() {
                    src.rows.add(&self.expr(&s.expr, &[&scope])?.deps());
                }
                Out {
                    cols: self.exprs(&d.select_expr, &scope)?,
                    rows: src.rows,
                }
            }
            LogicalPlan::Unnest(u) => {
                let (mut src, scope) = input(self, &u.input)?;
                for c in &u.exec_columns {
                    src.rows.add(&lookup(&[&scope], c)?.deps());
                }
                let cols = u
                    .dependency_indices
                    .iter()
                    .map(|&i| src.cols[i].clone())
                    .collect();
                Out {
                    cols,
                    rows: src.rows,
                }
            }
            LogicalPlan::RecursiveQuery(r) => {
                let mut state = self.plan(&r.static_term)?;
                for _ in 0..50 {
                    self.ctes.insert(r.name.clone(), state.clone());
                    let more = self.plan(&r.recursive_term)?;
                    let mut next = state.clone();
                    for (a, b) in next.cols.iter_mut().zip(&more.cols) {
                        a.add(b);
                    }
                    next.rows.add(&more.rows);
                    if next == state {
                        break;
                    }
                    state = next;
                }
                self.ctes.remove(&r.name);
                state
            }
            LogicalPlan::Values(v) => {
                let empty: Scope = (Arc::new(DFSchema::empty()), Vec::new());
                let mut cols = vec![Col::default(); p.schema().fields().len()];
                for row in &v.values {
                    for (c, e) in cols.iter_mut().zip(row) {
                        c.add(&self.expr(e, &[&empty])?);
                    }
                }
                Out {
                    cols,
                    rows: Col::default(),
                }
            }
            LogicalPlan::EmptyRelation(_) => Out {
                cols: vec![Col::default(); p.schema().fields().len()],
                rows: Col::default(),
            },
            other => return Err(unsupported(format!("plan node {}", other.display()))),
        })
    }
}

struct Planned {
    plan: LogicalPlan,
    stubs: BTreeSet<String>,
    unknown: BTreeSet<String>,
}

fn plan_statement(input: &Input, statement: &Statement, lenient: bool) -> Result<Planned> {
    let provider = Provider::new(input, lenient)?;
    let planner = SqlToRel::new_with_options(&provider, ParserOptions::default());
    let plan = planner.statement_to_plan(statement.clone())?;
    Ok(Planned {
        plan,
        stubs: provider.stubs.borrow().clone(),
        unknown: provider.unknown.borrow().clone(),
    })
}

fn run(input: &Input) -> Output {
    let fail = |status: &'static str, message: String| Output {
        version: VERSION,
        status,
        message,
        columns: Vec::new(),
    };
    let mut statements = match DFParser::parse_sql_with_dialect(&input.sql, &DuckDbDialect {}) {
        Ok(s) => s,
        Err(e) => return fail("failed", format!("parse: {e}")),
    };
    let Some(statement) = statements.pop_front() else {
        return fail("failed", "no statement".into());
    };
    let (planned, lenient) = match plan_statement(input, &statement, false) {
        Ok(p) => (p, false),
        Err(first) => match plan_statement(input, &statement, true) {
            Ok(p) => (p, true),
            Err(_) => return fail("failed", format!("plan: {first}")),
        },
    };
    if !planned.unknown.is_empty() {
        return fail(
            "unresolved",
            format!(
                "neither a DataFusion nor a DuckDB scalar function: {:?}",
                planned.unknown
            ),
        );
    }
    let Planned { plan, stubs, .. } = planned;
    let mut walker = Walker {
        stubs: &stubs,
        macros: &input.macros,
        ctes: HashMap::new(),
        outer: Vec::new(),
    };
    let out = match walker.plan(&plan) {
        Ok(o) => o,
        Err(e) => return fail("unresolved", format!("lineage: {e}")),
    };
    let kinds = ["exact", "conservative", "unresolved"];
    let columns = plan
        .schema()
        .fields()
        .iter()
        .zip(out.cols)
        .map(|(f, mut c)| {
            c.add(&out.rows);
            OutColumn {
                name: f.name().clone(),
                value: c.value,
                control: c.control,
                kind: kinds[c.kind as usize],
            }
        })
        .collect();
    let mut notes = Vec::new();
    if lenient {
        notes.push("planned with lenient functions".to_string());
    }
    if !stubs.is_empty() {
        notes.push(format!("stubs: {stubs:?}"));
    }
    let message = notes.join("; ");
    Output {
        version: VERSION,
        status: "ok",
        message,
        columns,
    }
}

fn main() {
    let mut text = String::new();
    if let Err(e) = std::io::stdin().read_to_string(&mut text) {
        eprintln!("stdin: {e}");
        std::process::exit(2);
    }
    let input: Input = match serde_json::from_str(&text) {
        Ok(i) => i,
        Err(e) => {
            eprintln!("input: {e}");
            std::process::exit(2);
        }
    };
    match serde_json::to_string(&run(&input)) {
        Ok(json) => println!("{json}"),
        Err(e) => {
            eprintln!("output: {e}");
            std::process::exit(2);
        }
    }
}
