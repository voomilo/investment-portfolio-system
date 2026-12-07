import re
import shutil
import subprocess
from pathlib import Path

import pytest
from graphql import parse, validate

from app.gateway.schema import schema


def test_web_entry_and_static_assets_are_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Капитал" in response.text
    assert "/static/app.js" in response.text and "/static/style.css" in response.text
    assert response.headers["cache-control"] == "no-cache"
    for name in ("app.js", "api.js", "format.js", "style.css"):
        result = client.get("/static/" + name)
        assert result.status_code == 200 and result.content
    assert client.get("/graphql").status_code == 200


def test_every_frontend_operation_matches_runtime_schema():
    text = Path("app/web/api.js").read_text(encoding="utf-8")
    documents = [
        value for value in re.findall(r"`([^`]+)`", text) if value.strip().startswith(("query ", "mutation "))
    ]
    assert len(documents) >= 20
    for document in documents:
        assert not validate(schema._schema, parse(document)), document


@pytest.mark.parametrize("token", ["investor-token", "broker-token", "admin-token"])
def test_category_picker_is_available_to_authenticated_roles(query, token):
    result = query("{assetCategories{id name isActive}}", token)
    assert "errors" not in result, result
    assert {"Акции", "Облигации"} <= {row["name"] for row in result["data"]["assetCategories"]}


def test_category_picker_requires_authentication(query):
    result = query("{assetCategories{id name}}", None)
    assert result["errors"][0]["extensions"]["code"] == "UNAUTHENTICATED"


def test_empty_category_is_persistent_and_selectable(api):
    created = api.mutate(
        "manageAssetCategory",
        "AssetCategoryInput",
        {"name": "Empty UI category"},
        "id name",
        token="admin-token",
    )
    categories = api.query("{assetCategories{id name}}", "broker-token")
    assert created in categories["data"]["assetCategories"]
    assets = api.query("{assets{nodes{category{id}}}}")["data"]["assets"]["nodes"]
    assert all(row["category"]["id"] != created["id"] for row in assets)


@pytest.mark.skipif(shutil.which("node") is None, reason="Optional Node syntax and formatting checks")
def test_client_syntax_and_exact_safe_display():
    for file in ("app.js", "api.js", "format.js"):
        subprocess.run(
            ["node", "--check", str(Path("app/web") / file)], check=True, capture_output=True, text=True
        )
    code = """import assert from 'node:assert/strict';
import {formatNumber,escapeHtml} from './app/web/format.js';
assert.equal(formatNumber('999999999999999999.99').replace(/\\s/g,''),'999999999999999999,99');
assert.equal(formatNumber('0E-8'),'0,00');
assert.equal(formatNumber('1E-8'),'0,00000001');
assert.equal(formatNumber('12.50000000'),'12,50');
assert.equal(formatNumber('-100.01'),'-100,01');
assert.equal(escapeHtml('<script>"test"</script>'), '&lt;script&gt;&quot;test&quot;&lt;/script&gt;');
"""
    subprocess.run(["node", "--input-type=module", "-e", code], check=True, capture_output=True, text=True)
