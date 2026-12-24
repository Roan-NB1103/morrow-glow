#!/usr/bin/env python3
"""A stand-in for the open-ontologies binary in the Control Plane's tests:
speaks MCP over stdio like `open-ontologies serve` and answers onto_load,
onto_stats and onto_query with canned results, so that the adapter's
protocol handling is tested without the 20-minute build. FAKE_MODE in the
arguments' place: --data-dir DIR serve --tools-allow LIST [fail-load]."""
import json
import sys

fail_load = "fail-load" in sys.argv
args_ok = sys.argv[1] == "--data-dir" and sys.argv[3:6] == ["serve", "--tools-allow", "onto_load,onto_stats,onto_query"]

CLASSES = {"results": [
    {"c": "<https://e/r#Order>", "label": "\"Order\"", "comment": "\"An order\"@en"},
    {"c": "<https://e/r#OrderLine>", "label": "\"Order line\"", "table": "\"gold.fct_order_items\""},
    {"c": "<https://e/r#Refund>", "parent": "<https://e/r#Payment>"},
    {"c": "<https://e/r#Refund>", "parent": "<https://e/r#Money>"},
]}
PROPS = {"results": [
    {"p": "<https://e/r#hasLine>", "kind": "<http://www.w3.org/2002/07/owl#ObjectProperty>",
     "domain": "<https://e/r#Order>", "range": "<https://e/r#OrderLine>"},
    {"p": "<https://e/r#lineAmount>", "kind": "<http://www.w3.org/2002/07/owl#DatatypeProperty>",
     "domain": "<https://e/r#OrderLine>", "column": "\"line_amount\""},
]}
HEADER = {"results": [{"o": "<https://e/r>", "label": "\"Fake\"", "version": "\"1\""}]}


def text(value):
    return {"content": [{"type": "text", "text": json.dumps(value)}]}


for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    method, params = msg["method"], msg.get("params", {})
    if method == "initialize":
        result = {"serverInfo": {"name": "fake-open-ontologies", "version": "0"}, "capabilities": {}}
    elif method == "tools/call" and params["name"] == "onto_load":
        ok = args_ok and not fail_load and "turtle" in params["arguments"]
        result = text({"ok": True, "triples_loaded": 7} if ok else {"error": "refused"})
    elif method == "tools/call" and params["name"] == "onto_stats":
        result = text({"triples": 7})
    elif method == "tools/call" and params["name"] == "onto_query":
        q = params["arguments"]["query"]
        result = text(HEADER if "owl:Ontology" in q else PROPS if "?kind" in q else CLASSES)
    else:
        result = None
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
