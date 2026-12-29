import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


class ClinicalGenomics(shared.LiteraturePlugin):
    names = ["clingen_gene", "clingen_classifications", "search_civic", "civic_record", "open_targets", "open_targets_query"]
    primary_client = "clingen"
    other_hosts = ["actionability.clinicalgenome.org", "erepo.genome.network", "civicdb.org", "api.platform.opentargets.org"]
    structured_search = ["search_civic"]

    def test_query_variables_and_cursor(self):
        result = {"nodes": [{"id": 5}], "pageInfo": {"hasNextPage": True, "endCursor": "MQ"}}
        with patch.object(self.module.civic, "get", return_value={"data": {"result": result}}) as request:
            value = self.call("search_civic", kind="diseases", query="public term")
            body = request.call_args.kwargs["body"]
            self.assertNotIn("public term", body["query"])
            self.assertEqual(body["variables"]["q"], "public term")
            self.assertEqual(value["next_cursor"], "MQ")
            self.call("search_civic", kind="therapies", gene_id=1, error=True)
            request.assert_called_once()

    def test_clingen_exact_symbol(self):
        self.get.return_value = {"rows": [{"symbol": "MB", "classification": "test"}, {"symbol": "MBD1"}]}
        self.assertEqual(self.call("clingen_gene", view="validity", gene="mb")["records"],
                         [{"symbol": "MB", "classification": "test"}])

    def test_graphql_error_rejects_partial_data(self):
        with patch.object(self.module.targets, "get", return_value={"errors": [{"message": "internal"}], "data": {}}):
            message = self.call("open_targets", view="drug", query="CHEMBL25", error=True)
            self.assertNotIn("internal", message)

    def test_named_open_targets_read_has_an_explicit_operation_and_bound_values(self):
        document = "query Drug($id:String!){drug(chemblId:$id){id name}}"
        reply = {"data": {"drug": {"id": "CHEMBL25", "name": "ASPIRIN"}}}
        with patch.object(self.module.targets, "get", return_value=reply) as request:
            result = self.call("open_targets_query", query=document, variables_json='{"id":"CHEMBL25"}')
            self.assertEqual(result["records"], [reply["data"]])
            request.assert_called_once_with("/api/v4/graphql",
                                            body={"operationName": "Drug", "query": document,
                                                  "variables": {"id": "CHEMBL25"}})
            for invalid in ("{search}", "mutation Change {name}", "query Data {name} mutation Extra {id}",
                            "subscription Updates {data}", "query Data {name} subscription More {data}"):
                self.call("open_targets_query", query=invalid, error=True)
            for invalid in ("", "[]", "not json"):
                self.call("open_targets_query", query=document, variables_json=invalid, error=True)
            request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
