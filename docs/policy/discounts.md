# Sales discount policy

Larkspur Field Supply Co. (fictitious). Owner: Finance, with Sales Operations.
Effective 2026-12-01. This is sandbox data for testing a software factory.

## What counts as the discount

The discount on a sales order is the total reduction from the price-list value of the
order: line discounts plus the order-level discount, as a percentage of the price-list
value. It is measured to two decimal places.

## Who must approve

| Discount on the order | Approval needed before the order is submitted |
| --- | --- |
| 10.00% or less | None. Any sales user may submit. |
| More than 10.00%, up to 20.00% | A Sales Manager |
| More than 20.00%, up to 35.00% | The Sales Director |
| More than 35.00% | Not allowed. Finance must change the price list instead. |

A person with a higher approval role may approve a lower tier. The Sales Director may
approve any order a Sales Manager may approve.

The person who approves a discount must not be the person who created the order.

## Records

Finance needs to see who approved each discounted order and when.

## Not decided yet

Sales Operations has not said what happens when an approved order is changed afterwards.
Ask before building anything that depends on it.
