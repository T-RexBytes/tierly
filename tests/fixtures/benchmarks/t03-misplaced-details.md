# Inventory architecture

## `inventory/__init__.py`

The package exposes the domain types and core operations.

## `inventory/cli.py`

Provides the command-line interface for an inventory snapshot.

## `inventory/models.py`

Defines the data types shared by the inventory modules.

## `inventory/pagination.py`

Slices sequences into one-based pages.

## `inventory/pricing.py`

Handles money calculations for inventory orders.

## `inventory/report.py`

Formats plain-text inventory reports.

## `inventory/storage.py`

Persists inventory snapshots as UTF-8 JSON.

## `inventory/store.py`

Manages the in-memory inventory records.

## Module details

Public functions and methods: `add_item`, `remove_item`, `find_item`, `list_items`,
`apply_discount`, `add_tax`, `order_total`, `paginate`, `save_json`, `load_json`,
`stock_report`, `main`.

Dependencies: `__init__` re-exports from `models`, `store`, `pagination`, `pricing`,
`report`, and `storage`; `store` uses `models`; `pricing` uses `models`; `storage`
uses `models` and `store`; `report` uses `store`; `cli` uses `models`, `storage`,
and `report`; `models` and `pagination` use only the standard library.
