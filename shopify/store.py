"""Runs Admin GraphQL on the demo store through the Shopify CLI, which holds the store login.

    python shopify/store.py "query { shop { name } }"

Log in once with:
    shopify store auth -s daily-brew-demo.myshopify.com --scopes read_products,write_products,...
The CLI keeps the access token on this machine; nothing secret lives in this repository.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

STORE = os.environ.get("SHOPIFY_STORE", "daily-brew-demo.myshopify.com")
SHOPIFY = "shopify.cmd" if os.name == "nt" else "shopify"


class GraphQLError(Exception):
    pass


def run(query, variables=None, mutation=False, tries=4):
    """The `data` of a GraphQL response. Raises GraphQLError on errors or userErrors.
    A call that comes back with no answer at all (network, rate limit) is tried again after a pause;
    every write here names its target (handle, id, title), so doing it twice changes nothing."""
    for attempt in range(tries):
        try:
            return once(query, variables, mutation)
        except NoAnswer:
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt * 2)


class NoAnswer(GraphQLError):
    pass


def once(query, variables, mutation):
    with tempfile.TemporaryDirectory() as folder:
        query_file = os.path.join(folder, "query.graphql")
        with open(query_file, "w", encoding="utf-8") as f:
            f.write(query)
        command = [SHOPIFY, "store", "execute", "--store", STORE, "--json", "--query-file", query_file]
        if variables is not None:
            variable_file = os.path.join(folder, "variables.json")
            with open(variable_file, "w", encoding="utf-8") as f:
                json.dump(variables, f)
            command += ["--variable-file", variable_file]
        if mutation:
            command.append("--allow-mutations")
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    text = done.stdout
    if "{" not in text:
        raise NoAnswer((done.stderr or text).strip()[-800:])
    body = json.loads(text[text.find("{"):])
    if body.get("errors"):
        raise GraphQLError(json.dumps(body["errors"])[:800])
    data = body.get("data", body)
    for value in data.values():
        if isinstance(value, dict) and value.get("userErrors"):
            raise GraphQLError(json.dumps(value["userErrors"])[:800])
    return data


def core_variants():
    """{sku: variant gid} for the core range and the gifts (every product not tagged "Big range")."""
    data = run("""query { products(first: 100, query: "tag_not:'Big range'") { nodes { variants(first: 5) {
        nodes { id sku } } } } }""")
    return {v["sku"]: v["id"] for p in data["products"]["nodes"] for v in p["variants"]["nodes"] if v["sku"]}


def collection_ids():
    """{title: collection gid}."""
    return {c["title"]: c["id"] for c in run("""query { collections(first: 100) { nodes { id title } } }""")["collections"]["nodes"]}


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], mutation="mutation" in sys.argv[1]), indent=2, ensure_ascii=False))
