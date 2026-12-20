"""Shared test helpers: an in-memory stand-in for a boto3 DynamoDB Table."""

from typing import Any

import pytest


def _matches(condition: Any, item: dict) -> bool:
    """Evaluate the boto3 condition objects DynamoStore uses (eq, begins_with, between, &)."""
    kind = type(condition).__name__
    values = condition.get_expression()["values"]
    if kind == "And":
        return all(_matches(c, item) for c in values)
    attr = item.get(values[0].name)
    if kind == "Equals":
        return attr == values[1]
    if kind == "BeginsWith":
        return isinstance(attr, str) and attr.startswith(values[1])
    if kind == "Between":
        return attr is not None and values[1] <= attr <= values[2]
    raise NotImplementedError(kind)


class FakeTable:
    """Enough of a boto3 Table for DynamoStore: conditions, sort order, Limit, scan paging."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}

    def put_item(self, Item: dict) -> None:
        self.items[(Item["PK"], Item["SK"])] = Item

    def get_item(self, Key: dict) -> dict:
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": item} if item else {}

    def delete_item(self, Key: dict) -> None:
        self.items.pop((Key["PK"], Key["SK"]), None)

    def update_item(
        self,
        Key: dict,
        UpdateExpression: str,
        ConditionExpression: str,
        ExpressionAttributeNames: dict,
        ExpressionAttributeValues: dict,
    ) -> None:
        """Only set_draft_status's shape: SET status and status_reason IF status = :expect."""
        from botocore.exceptions import ClientError

        assert UpdateExpression == "SET #s = :new, status_reason = :reason"
        assert ConditionExpression == "#s = :expect"
        attr = ExpressionAttributeNames["#s"]
        item = self.items.get((Key["PK"], Key["SK"]))
        if item is None or item.get(attr) != ExpressionAttributeValues[":expect"]:
            error = {"Error": {"Code": "ConditionalCheckFailedException", "Message": "no"}}
            raise ClientError(error, "UpdateItem")
        item[attr] = ExpressionAttributeValues[":new"]
        item["status_reason"] = ExpressionAttributeValues[":reason"]

    def batch_writer(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def _sorted(self) -> list[dict]:
        return sorted(self.items.values(), key=lambda i: (i["PK"], i["SK"]))

    def scan(self, FilterExpression: Any = None, ExclusiveStartKey: Any = None) -> dict:
        items = [
            i for i in self._sorted() if FilterExpression is None or _matches(FilterExpression, i)
        ]
        if ExclusiveStartKey is None and len(items) > 1:  # two pages, to exercise pagination
            return {"Items": items[:1], "LastEvaluatedKey": {"PK": "x"}}
        return {"Items": items[1:] if ExclusiveStartKey is not None else items}

    def query(
        self,
        KeyConditionExpression: Any,
        ScanIndexForward: bool = True,
        Limit: int | None = None,
        ExclusiveStartKey: Any = None,
    ) -> dict:
        items = [i for i in self._sorted() if _matches(KeyConditionExpression, i)]
        if not ScanIndexForward:
            items.reverse()
        if Limit is not None and len(items) > Limit:
            return {"Items": items[:Limit], "LastEvaluatedKey": {"PK": "more"}}
        return {"Items": items}


@pytest.fixture
def table() -> FakeTable:
    return FakeTable()
