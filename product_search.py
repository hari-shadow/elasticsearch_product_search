import os
from pathlib import Path

import pandas as pd
from elasticsearch import Elasticsearch, helpers


INDEX_NAME = "products"
DATA_FILE = Path(__file__).parent / "ecommerce_data.csv"


def connect_to_elasticsearch():
    """Connect to a local Elasticsearch server."""
    es = Elasticsearch(
        "http://localhost:9200",
        basic_auth=("elastic", "CPJxod6F"),
        verify_certs=False
    )

    if not es.ping():
        raise ConnectionError("Could not connect to Elasticsearch.")

    print("Connected to Elasticsearch.")
    return es

def create_index(es, force_reset=True):
    """Create the products index with an explicit mapping.

    force_reset=True drops any existing index first. This makes the
    script idempotent: the index on disk always matches the mapping
    defined here. Without this, a leftover index from an earlier run
    (e.g. one created before `price` existed in the mapping, or before
    the CSV schema settled) silently survives because `exists()` is
    True, and every downstream query breaks in confusing ways.
    """
    if es.indices.exists(index=INDEX_NAME):
        if not force_reset:
            return
        es.indices.delete(index=INDEX_NAME)
        print(f"Deleted stale index: {INDEX_NAME}")

    mapping = {
        "properties": {
            "product_name": {"type": "text"},
            "description": {"type": "text"},
            "price": {"type": "float"},
            "brand": {
                "type": "keyword",
                "fields": {"lower": {"type": "keyword", "normalizer": "lowercase_normalizer"}},
            },
            "category": {
                "type": "keyword",
                "fields": {"lower": {"type": "keyword", "normalizer": "lowercase_normalizer"}},
            },
            "tags": {"type": "text"},
        }
    }

    settings = {
        "analysis": {
            "normalizer": {
                "lowercase_normalizer": {"type": "custom", "filter": ["lowercase"]}
            }
        }
    }

    es.indices.create(index=INDEX_NAME, mappings=mapping, settings=settings)
    print(f"Created index: {INDEX_NAME}")


def load_products():
    """Load the CSV into a pandas DataFrame."""
    df = pd.read_csv(DATA_FILE)

    required = {
        "id", "product_name", "description",
        "price", "brand", "category", "tags"
    }

    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV is missing columns: {sorted(missing)}")

    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df = df.dropna(subset=["price"])

    return df


def index_products(es, df):
    """Bulk-index all products."""
    actions = []

    for _, row in df.iterrows():
        actions.append({
            "_index": INDEX_NAME,
            "_id": str(row["id"]),
            "_source": {
                "product_name": str(row["product_name"]),
                "description": str(row["description"]),
                "price": float(row["price"]),
                "brand": str(row["brand"]),
                "category": str(row["category"]),
                "tags": str(row["tags"]),
            },
        })

    helpers.bulk(es, actions)
    es.indices.refresh(index=INDEX_NAME)

    print(f"Indexed {len(actions)} products.")


def search_products(es, query, size=5):
    """Full-text search across product name, description and tags."""
    body = {
        "query": {
            "multi_match": {
                "query": query,
                "fields": [
                    "product_name^3",
                    "description",
                    "tags",
                ],
                "fuzziness": "AUTO",
            }
        },
        "size": size,
    }

    response = es.search(index=INDEX_NAME, body=body)
    return response["hits"]["hits"]


def filter_products(es, query="", brand=None, category=None,
                    min_price=None, max_price=None, size=5):
    """Search with filters. Filters do not affect relevance scoring."""
    must = []

    if query:
        must.append({
            "multi_match": {
                "query": query,
                "fields": ["product_name^3", "description", "tags"],
                "fuzziness": "AUTO",
            }
        })
    else:
        must.append({"match_all": {}})

    filters = []

    if brand:
        filters.append({"term": {"brand.lower": brand.lower()}})

    if category:
        filters.append({"term": {"category.lower": category.lower()}})

    if min_price is not None or max_price is not None:
        price_range = {}
        if min_price is not None:
            price_range["gte"] = min_price
        if max_price is not None:
            price_range["lte"] = max_price

        filters.append({"range": {"price": price_range}})

    body = {
        "query": {
            "bool": {
                "must": must,
                "filter": filters,
            }
        },
        "size": size,
    }

    response = es.search(index=INDEX_NAME, body=body)
    return response["hits"]["hits"]


def sort_products(es, field="price", descending=False, size=5):
    """Return products sorted by a field instead of relevance."""
    order = "desc" if descending else "asc"

    body = {
        "query": {"match_all": {}},
        "sort": [{field: {"order": order}}],
        "size": size,
    }

    response = es.search(index=INDEX_NAME, body=body)
    return response["hits"]["hits"]


def aggregate_products(es):
    """Show simple brand/category aggregations and price buckets."""
    body = {
        "size": 0,
        "aggs": {
            "brands": {
                "terms": {"field": "brand", "size": 10}
            },
            "categories": {
                "terms": {"field": "category", "size": 10}
            },
            "price_ranges": {
                "range": {
                    "field": "price",
                    "ranges": [
                        {"to": 1000},
                        {"from": 1000, "to": 5000},
                        {"from": 5000},
                    ],
                }
            },
        },
    }

    response = es.search(index=INDEX_NAME, body=body)
    return response["aggregations"]


def autocomplete(es, text, size=5):
    """Simple autocomplete using a prefix query on product_name."""
    body = {
        "query": {
            "match_phrase_prefix": {
                "product_name": text
            }
        },
        "_source": ["product_name"],
        "size": size,
    }

    response = es.search(index=INDEX_NAME, body=body)
    return response["hits"]["hits"]


def display_products(hits):
    if not hits:
        print("\nNo products found.")
        return

    print()
    for number, hit in enumerate(hits, start=1):
        product = hit["_source"]
        print(f"{number}. {product['product_name']}")
        print(f"   Brand: {product['brand']}")
        print(f"   Category: {product['category']}")
        print(f"   Price: ₹{product['price']:,.2f}")
        print(f"   Score: {hit.get('_score')}")
        print(f"   {product['description']}")
        print()


def show_aggregations(aggregations):
    print("\nBrands:")
    for bucket in aggregations["brands"]["buckets"]:
        print(f"  {bucket['key']}: {bucket['doc_count']}")

    print("\nCategories:")
    for bucket in aggregations["categories"]["buckets"]:
        print(f"  {bucket['key']}: {bucket['doc_count']}")

    print("\nPrice ranges:")
    labels = ["Below ₹1,000", "₹1,000 - ₹5,000", "Above ₹5,000"]
    for label, bucket in zip(labels, aggregations["price_ranges"]["buckets"]):
        print(f"  {label}: {bucket['doc_count']}")


def run_cli(es):
    while True:
        print("\n" + "=" * 45)
        print("       Elasticsearch Product Search")
        print("=" * 45)
        print("1. Search products")
        print("2. Filter products")
        print("3. Sort by price")
        print("4. Product statistics")
        print("5. Autocomplete")
        print("6. Exit")

        choice = input("\nChoose an option: ").strip()

        if choice == "1":
            query = input("Search: ").strip()
            hits = search_products(es, query)
            display_products(hits)

        elif choice == "2":
            query = input("Search text (press Enter to skip): ").strip()
            brand = input("Brand (press Enter to skip): ").strip() or None
            category = input("Category (press Enter to skip): ").strip() or None

            min_text = input("Minimum price (press Enter to skip): ").strip()
            max_text = input("Maximum price (press Enter to skip): ").strip()

            min_price = float(min_text) if min_text else None
            max_price = float(max_text) if max_text else None

            hits = filter_products(
                es,
                query=query,
                brand=brand,
                category=category,
                min_price=min_price,
                max_price=max_price,
            )
            display_products(hits)

        elif choice == "3":
            direction = input("Type 'asc' for low-to-high or 'desc' for high-to-low: ")
            hits = sort_products(es, descending=direction.lower() == "desc")
            display_products(hits)

        elif choice == "4":
            aggregations = aggregate_products(es)
            show_aggregations(aggregations)

        elif choice == "5":
            text = input("Start typing a product name: ").strip()
            hits = autocomplete(es, text)
            print()
            for hit in hits:
                print(f"- {hit['_source']['product_name']}")

        elif choice == "6":
            print("Goodbye.")
            break

        else:
            print("Invalid option. Choose 1-6.")


def main():
    es = connect_to_elasticsearch()
    create_index(es)

    df = load_products()
    print(f"Loaded {len(df)} products from CSV.")

    index_products(es, df)
    run_cli(es)


if __name__ == "__main__":
    main()