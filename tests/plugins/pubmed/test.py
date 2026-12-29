import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree.ElementTree import fromstring

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import literature_plugin as shared


ARTICLES = """<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation><PMID>123</PMID><Article>
      <ArticleTitle>Title <i>with</i> markup</ArticleTitle>
      <Journal><JournalIssue><PubDate><MedlineDate>2022 Dec</MedlineDate></PubDate></JournalIssue>
        <Title>Journal</Title></Journal>
      <AuthorList><Author><CollectiveName>Team</CollectiveName></Author></AuthorList>
      <Abstract><AbstractText Label="Results">A <b>small</b> change.</AbstractText></Abstract>
      <PublicationTypeList><PublicationType>Retracted Publication</PublicationType></PublicationTypeList>
    </Article></MedlineCitation>
    <PubmedData>
      <ArticleIdList><ArticleId IdType="pmc">PMC789</ArticleId><ArticleId IdType="doi">10.1234/a</ArticleId></ArticleIdList>
      <ReferenceList><Reference><ArticleIdList><ArticleId IdType="doi">10.1234/cited</ArticleId></ArticleIdList></Reference></ReferenceList>
    </PubmedData>
  </PubmedArticle>
  <PubmedBookArticle><BookDocument><PMID>456</PMID>
    <Book><BookTitle>Book</BookTitle><PubDate><Year>2021</Year></PubDate></Book>
    <ArticleTitle>Chapter</ArticleTitle>
  </BookDocument></PubmedBookArticle>
</PubmedArticleSet>"""


class Pubmed(shared.LiteraturePlugin):
    names = ["search_articles", "get_article"]
    if shared.ROOT.name == "0.3.0":
        names = names + ["match_citation", "resolve_article", "related_articles", "read_open_article"]
        other_hosts = ["pubmed.ncbi.nlm.nih.gov", "www.ebi.ac.uk", "www.ncbi.nlm.nih.gov", "pmc.ncbi.nlm.nih.gov"]

    @unittest.skipUnless(shared.ROOT.name in ("0.2.0", "0.3.0"), "Cursor support starts in 0.2.0")
    def test_search_cursor_and_ncbi_cutoff(self):
        self.get.side_effect = [{"esearchresult": {"idlist": ["456", "123"], "count": "12000"}},
                                fromstring(ARTICLES)]
        data = self.call("search_articles", query="a", limit=2, cursor="9997")
        self.assertEqual(self.params(self.get.call_args_list[0])["retstart"], ["9997"])
        self.assertTrue(data["truncated"])
        self.assertNotIn("next_cursor", data)
        self.call("search_articles", query="a", limit=2, cursor="9998", error=True)
        self.assertEqual(self.get.call_count, 2)

    def test_search_and_fetch_in_relevance_order(self):
        self.get.side_effect = [{"esearchresult": {"idlist": ["456", "123", "9"]}}, fromstring(ARTICLES)]
        result = self.call("search_articles", query="sleep[Title] & time", limit=3)
        search, fetch = self.get.call_args_list
        self.assertEqual(parse_qs(urlsplit(search.args[0]).query)["term"], ["sleep[Title] & time"])
        self.assertEqual(parse_qs(urlsplit(fetch.args[0]).query)["id"], ["456,123,9"])
        self.assertEqual(result["missing_pmids"], ["9"])
        book, paper = result["records"]
        self.assertEqual((book["pmid"], book["venue"], book["year"]), ("456", "Book", 2021))
        self.assertIsNone(book["abstract"])
        self.assertEqual((paper["pmid"], paper["doi"], paper["year"]), ("123", "10.1234/a", 2022))
        self.assertEqual(paper["pmc_url"], "https://pmc.ncbi.nlm.nih.gov/articles/PMC789/")
        self.assertEqual(paper["abstract"], "Results: A small change.")
        self.assertEqual(paper["title"], "Title with markup")
        self.assertEqual(paper["publication_types"], ["Retracted Publication"])

    def test_empty_or_failed_search_does_not_fetch(self):
        self.get.side_effect = [{"esearchresult": {"idlist": []}}, {"esearchresult": {"errorlist": {"fieldsnotfound": ["bad"]}}}]
        self.assertEqual(self.call("search_articles", query="nothing")["records"], [])
        self.call("search_articles", query="thing[bad]", error=True)
        self.assertEqual(self.get.call_count, 2)

    def test_pmid_must_match(self):
        self.call("get_article", pmid="123,456", error=True)
        self.get.assert_not_called()
        root = fromstring(ARTICLES)
        root.remove(root.find("PubmedBookArticle"))
        self.get.return_value = root
        self.assertEqual(self.call("get_article", pmid="123")["records"][0]["authors"], ["Team"])
        self.call("get_article", pmid="9", error=True)

    @unittest.skipUnless(shared.ROOT.name == "0.3.0", "Added in 0.3.0")
    def test_convert_ids_matches_exact_pmcid_and_retains_license(self):
        row = {"source": "MED", "id": "123", "pmid": "123", "pmcid": "PMC789", "license": "cc by"}
        data = {"resultList": {"result": [row, {**row, "pmcid": "PMC987"}]}}
        api = self.enter_mock(shared.patch.object(self.module.europe, "get", return_value=data))
        match, = self.call("resolve_article", identifier="pmc789")["records"]
        self.assertEqual(api.call_args.kwargs["params"]["query"], "PMCID:PMC789")
        self.assertEqual((match["pmid"], match["license"]), ("123", "cc by"))
        self.assertEqual(self.call("resolve_article", identifier="PMC123")["records"], [])
        self.get.assert_not_called()

    @unittest.skipUnless(shared.ROOT.name == "0.3.0", "Added in 0.3.0")
    def test_ncbi_metadata_after_an_outage_validates_article_identity(self):
        xml = fromstring("""<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">
        <record><header><identifier>oai:pubmedcentral.nih.gov:789</identifier><setSpec>pmc-open</setSpec></header>
        <metadata><article><front><article-meta><article-id pub-id-type="pmcid">PMC789</article-id>
        <article-id pub-id-type="pmid">123</article-id><article-id pub-id-type="doi">10.1234/a</article-id>
        <permissions><license xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="https://example.org/terms"/>
        </permissions></article-meta></front></article></metadata></record></OAI-PMH>""")
        self.enter_mock(shared.patch.object(self.module.europe, "get",
                                            side_effect=self.protocol.ServiceUnavailable("upstream error")))
        oai = self.enter_mock(shared.patch.object(self.module.pmc, "get", return_value=xml))
        self.get.side_effect = [{"esearchresult": {"idlist": ["123", "456"]}}, fromstring(ARTICLES)]
        item, = self.call("resolve_article", identifier="10.1234/a")["records"]
        self.assertEqual((item["pmid"], item["pmcid"], item["license"]), ("123", "PMC789", "https://example.org/terms"))
        self.assertEqual(oai.call_args.kwargs["params"]["metadataPrefix"], "pmc_fm")
        self.call("resolve_article", identifier="PMC790", index="ncbi", error=True)

    @unittest.skipUnless(shared.ROOT.name == "0.3.0", "Added in 0.3.0")
    def test_resolution_respects_explicit_index_and_rate_limits(self):
        with shared.patch.object(self.module.europe, "get") as europe:
            europe.side_effect = self.protocol.ServiceUnavailable("unavailable")
            self.call("resolve_article", identifier="123", index="europe_pmc", error=True)
            europe.side_effect = ValueError("rate limit")
            self.call("resolve_article", identifier="123", error=True)
            self.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
