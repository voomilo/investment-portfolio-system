from pathlib import Path

from graphql import (
    build_schema,
    get_named_type,
    graphql_sync,
    is_enum_type,
    is_input_object_type,
    is_object_type,
)

from app.gateway.schema import schema


def test_query_and_mutation_schema_matches_revised_lr2():
    design = build_schema(Path("docs/lr2-design.graphql").read_text(encoding="utf-8"))
    actual = schema._schema
    assert actual.mutation_type is not None
    visited = set()

    def visit(expected):
        name = expected.name
        if name in visited or name.startswith("__"):
            return
        visited.add(name)
        current = actual.get_type(name)
        assert current is not None, name
        if is_object_type(expected):
            assert set(current.fields) == set(expected.fields) | (
                {"assetCategories"} if name == "Query" else set()
            ), name
            for field, decl in expected.fields.items():
                got = current.fields[field]
                assert str(got.type) == str(decl.type), (name, field)
                assert set(got.args) == set(decl.args), (name, field)
                for arg, param in decl.args.items():
                    assert str(got.args[arg].type) == str(param.type), (name, field, arg)
                    visit(get_named_type(param.type))
                visit(get_named_type(decl.type))
        elif is_input_object_type(expected):
            assert set(current.fields) == set(expected.fields) | (
                {"assetCategories"} if name == "Query" else set()
            ), name
            for field, decl in expected.fields.items():
                assert str(current.fields[field].type) == str(decl.type), (name, field)
                visit(get_named_type(decl.type))
            query = '{__type(name:"' + name + '") {inputFields {name defaultValue}}}'
            assert graphql_sync(actual, query).data == graphql_sync(design, query).data, name
        elif is_enum_type(expected):
            assert set(current.values) == set(expected.values), name

    visit(design.query_type)
    visit(design.mutation_type)
    args_query = '{__type(name:"Query") {fields {name args {name defaultValue}}}}'
    actual_args = graphql_sync(actual, args_query).data
    actual_args["__type"]["fields"] = [
        field for field in actual_args["__type"]["fields"] if field["name"] != "assetCategories"
    ]
    assert actual_args == graphql_sync(design, args_query).data
    assert {
        "PortfolioDetails",
        "AssetConnection",
        "TradeConnection",
        "Currency",
        "Long",
        "PeriodInput",
    } <= visited
