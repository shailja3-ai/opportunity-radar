"""
Loads seed_data.json into the existing DynamoDB table.
Run in AWS CloudShell (region ap-southeast-2):  python3 setup_db.py
"""
import json
from decimal import Decimal
import boto3

REGION = "ap-southeast-2"   # must match the region where your tables are
TABLE = "Opportunities"

table = boto3.resource("dynamodb", region_name=REGION).Table(TABLE)

with open("seed_data.json", encoding="utf-8") as f:
    items = json.load(f, parse_float=Decimal)  # DynamoDB needs Decimal, not float

with table.batch_writer() as batch:
    for item in items:
        batch.put_item(Item=item)

print(f"Loaded {len(items)} opportunities into {TABLE}")
