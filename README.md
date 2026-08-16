# Elasticsearch Product Search

A simple product search app built with Python and Elasticsearch. Made this to deepen my understanding of Elasticsearch — mappings, indexing, search queries, filters, sorting, and aggregations.

## What it does

- Loads product data from a CSV file
- Indexes it into Elasticsearch with a custom mapping
- Lets you search, filter, sort, and view stats through a simple CLI

## Flow

1. **Connect** to a local Elasticsearch instance
2. **Create index** with a defined mapping (`price` as float, `brand`/`category` as keyword, etc.)
3. **Load CSV** into a pandas DataFrame
4. **Bulk index** the products into Elasticsearch
5. **Search** via CLI — full-text search, filters, sorting, autocomplete, and aggregations

## Tech used

- Python
- Elasticsearch (Python client)
- Pandas

## Run it

```bash
pip install -r requirements.txt
python product_search.py
```

Elasticsearch must be running locally on `http://localhost:9200`.