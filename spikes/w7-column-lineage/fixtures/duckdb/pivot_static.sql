pivot src.sales
on quarter in ('Q1', 'Q2')
using sum(amount)
group by region
