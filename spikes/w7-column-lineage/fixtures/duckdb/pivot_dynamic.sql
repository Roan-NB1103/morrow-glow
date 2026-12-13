pivot src.sales
on quarter
using sum(amount)
group by region
