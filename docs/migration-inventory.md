# SVAASA migration inventory

Inventory inspected from the repository. “Reversible” describes whether Django has a meaningful reverse operation; it is not a recommendation to reverse production changes without review.

| Application | Migration | Dependencies | Operations / data effect | Reversible | Lock / rewrite risk | Constraints, indexes, ordering concerns |
|---|---|---|---|---|---|---|
| products | 0001_initial | none | Creates Category, Product, ProductImage, ProductVariant, InventoryAdjustment; creates product indexes and variant uniqueness | Yes | Creates tables and indexes | Initial dependency for commerce and orders |
| products | 0002_productvariant_low_stock_threshold_and_more | products.0001 | Adds ProductVariant low-stock threshold; adds/updates inventory indexes and related model state | Yes | Additive columns/indexes; index creation may lock | Historical index names feed 0003 |
| products | 0003_reconcile_inventory_indexes | products.0002 | `SeparateDatabaseAndState`; conditionally renames/recreates two InventoryAdjustment indexes; reverse database operation is noop | No meaningful DB reverse | Backend-specific index operation; SQLite drops/recreates indexes; PostgreSQL rename behavior requires rehearsal | Must run after 0002; assumes old/new index-name possibilities |
| commerce | 0001_initial | products.0001 | Creates GuestSession, CartItem, WishlistItem; unique cart and wishlist constraints | Yes | Creates tables and constraints | Depends on products before orders |
| commerce | 0002_guestsession_user | commerce.0001, swappable auth user | Adds nullable one-to-one GuestSession.user | Yes | Additive column and unique relationship index | Auth dependency required |
| accounts | 0001_customer_profile_address | swappable auth user | Creates customer profile/address data | Yes | Creates table and foreign key | Independent of business transaction migrations |
| notifications | 0001_initial | auth user | Creates notification data and indexes/constraints defined by migration | Yes | Creates table | Used by order transition operations at runtime |
| analytics | 0001_initial | auth user / application dependencies as declared | Creates analytics models | Yes | Creates tables/indexes | Independent application branch |
| orders | 0001_initial | auth user, commerce.0002, products.0001 | Creates Order and OrderItem with initial status choices and foreign keys | Yes | Creates tables and foreign keys | Base for payments |
| orders | 0002_order_address_line2 | orders.0001 | Adds nullable/blank address line 2 field | Yes | Additive column | Sequential after 0001 |
| orders | 0003_order_stock_reserved | orders.0002 | Adds stock reservation field | Yes | Additive column | One of two 0003 branches |
| orders | 0003_alter_order_status | orders.0002 | Alters Order.status choices/field definition | Yes | Field alteration; may lock table | Second 0003 branch; merged explicitly |
| orders | 0004_merge_20261005_1406 | orders.0003_order_stock_reserved, orders.0003_alter_order_status | Graph merge with no schema operation | Yes | None | Required before 0005 |
| orders | 0005_order_status_history | orders.0004 | Creates OrderStatusHistory and order/created index | Yes | Creates table/index | Required before 0006 |
| orders | 0006_order_checkout_idempotency_key | orders.0005 | Adds checkout idempotency field and conditional unique constraint for non-empty `(user, key)` | Yes in Django metadata; constraint removal is operationally sensitive | Table alteration and unique index/constraint creation may lock; duplicate data blocks migration | Preflight duplicate check required; followed by 0007 |
| orders | 0007_alter_order_status | orders.0006 | Alters status field to include pending_payment and expired choices | Yes | Field alteration may lock; does not transform rows | Must follow 0006; existing values require preflight |
| payments | 0001_initial | orders.0001 | Creates Payment with one-to-one Order, unique gateway order ID, status, amount and provider fields | Yes | Creates table and unique index | Depends on base orders only |
| payments | 0002_refund | payments.0001, swappable auth user | Creates Refund and conditional unique non-empty gateway refund ID constraint | Yes | Creates table and conditional unique index | Refund references orders and users |
| payments | 0003_refund_idempotency_key | payments.0002 | Adds idempotency key, populates existing blank keys with UUIDs, then enforces uniqueness | Reverse data operation is noop; not safely data-reversible | Data migration scans/writes every affected Refund; uniqueness enforcement may lock | Must complete before later payment branch migrations |
| payments | 0003_webhookevent | payments.0003_refund_idempotency_key | Creates WebhookEvent with unique event ID, state, lease, processed timestamp, and claim token | Yes | Creates table and unique index | Same numeric prefix is intentional; dependency disambiguates branch |
| payments | 0004_refund_attempt_token | payments.0003_webhookevent | Adds nullable Refund.attempt_token | Yes | Additive column | Depends on webhook branch due to explicit graph |
| payments | 0005_refund_attempt_version | payments.0004_refund_attempt_token | Adds Refund.attempt_version with default zero | Yes | Additive column/default rewrite behavior depends on PostgreSQL version/table size | Final payment migration in current graph |

## Graph findings

- The duplicate `0003` names in `orders` and `payments` are explicit graph branches, not an unresolved conflict.
- `orders.0004_merge_20261005_1406` merges both order `0003` branches before continuing.
- `payments.0003_webhookevent` explicitly depends on `payments.0003_refund_idempotency_key`, so its numbering is unambiguous to Django.
- `makemigrations --check --dry-run` returned `No changes detected` during this batch.
- Full disposable SQLite migration rehearsal applied all migrations successfully.
- PostgreSQL graph application, lock duration, index behavior, and concurrency remain NOT VERIFIED.
