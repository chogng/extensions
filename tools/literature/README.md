# Research database plugins

Install only the sources you need. The [Literature Review skill](../../src/skills/literature-review/0.3.0/skills/literature-review/SKILL.md) guides source selection, checks identifiers and helps avoid counting a preprint and its published article twice. It grants no network access.

Each plugin runs a local MCP server using Ash's managed Python runtime. It makes HTTPS requests to public database APIs. The linked package guides include example arguments, the list of permitted hosts and important coverage limits. Queries and identifiers go to the data provider. Tool results are visible to the agent. Use public information only.

The 23 groups below are organized by task. Each link is a separately installable extension. Existing specialist plugins remain independent so that, for example, a GEO user does not need to grant access to all omics archives. The 28 plugins expose 120 local read tools without an API key. Several tools have a `view` or `kind` selector. A different view can use a different database, record type or time period.

| Task | Marketplace extensions | Data sources | Tools | Coverage |
| --- | --- | --- | ---: | --- |
| BioMart | [Ensembl BioMart](../../src/plugins/biomart/0.1.0/README.md) | Ensembl BioMart | 2 | Browse marts, datasets, attributes and filters. Retrieve annotations and translate identifiers in batches against the June 2026 snapshot. |
| PubMed | [PubMed](../../src/plugins/pubmed/0.3.0/README.md) | PubMed, PMC, Europe PMC | 6 | Match citations, convert identifiers, check licenses, follow related articles and page through available open text. |
| Clinical Trials | [ClinicalTrials.gov](../../src/plugins/clinical-trials/0.2.0/README.md) | ClinicalTrials.gov | 3 | Search by topic, eligibility, investigator or sponsor. Compare planned endpoints with posted measures. |
| ChEMBL | [ChEMBL](../../src/plugins/chembl/0.2.0/README.md) | ChEMBL | 5 | Find compounds, drugs and targets. Check reported activities, ADMET assays and mechanisms. |
| Preprints | [bioRxiv and medRxiv](../../src/plugins/biorxiv/0.2.1/README.md) | bioRxiv, medRxiv, Europe PMC, OpenAlex | 5 | Search each archive, verify versions and journal links, browse funders, subjects and archive statistics. |
| Variants | [Genetic Variants](../../src/plugins/variants/0.1.0/README.md) | gnomAD, ClinVar, dbSNP | 7 | Find individual records or regions, assembly mappings and constraint summaries. Distinguish the gnomAD ClinVar snapshot from NCBI records. |
| Clinical Genomics | [Clinical Genomics](../../src/plugins/clinical-genomics/0.1.0/README.md) | ClinGen, CIViC, Open Targets | 6 | Review curated evidence, assertions, molecular profiles and disease associations. Use a named Open Targets query to retrieve additional fields. |
| Expression | [GTEx Expression](../../src/plugins/expression/0.1.0/README.md) | GTEx | 4 | Compare tissue summaries, sample metadata and eQTL results. Check the dataset release before combining records. |
| Regulation | [Gene Regulation](../../src/plugins/regulation/0.1.0/README.md) | JASPAR, UniBind | 4 | Browse matrix versions, releases and binding datasets with links to original records. |
| Protein Annotation | [Protein Annotation](../../src/plugins/protein-annotation/0.1.0/README.md) | InterPro, Pfam, Human Protein Atlas, STRING | 6 | Inspect protein families, domains, annotations, associations and similarity scores. |
| RNA | [Rfam RNA](../../src/plugins/rna/0.1.0/README.md) | Rfam, RNAcentral | 4 | Look up families, archive files, mappings and existing annotations for exact indexed sequences. |
| Structures and Interactions | [Structures and Interactions](../../src/plugins/structures-interactions/0.1.0/README.md), [RCSB PDB](../../src/plugins/pdb/0.2.0/README.md) | EMDB, Complex Portal, IntAct, AlphaFold DB, RCSB PDB | 10 | Review maps, complexes, interaction evidence, predicted coverage, experimental structures, entities and ligands. |
| Omics Archives | [Omics Archives](../../src/plugins/omics-archives/0.1.0/README.md), [NCBI GEO](../../src/plugins/geo/0.2.0/README.md), [PRIDE](../../src/plugins/pride/0.2.0/README.md) | ArrayExpress, MetaboLights, MGnify, GEO, PRIDE | 13 | Follow study accessions, sample and file indexes, proteomics evidence and links to publications. |
| Genes and Ontologies | [Genes and Ontologies](../../src/plugins/genes-ontologies/0.1.0/README.md), [UniProt](../../src/plugins/uniprot/0.2.0/README.md) | MyGene.info, OLS, QuickGO, Reactome, UniProt | 5 | Resolve gene and protein records, browse ontology terms and connect annotations to pathways. |
| Drug Regulatory | [Drugs@FDA and Labels](../../src/plugins/drug-regulatory/0.1.0/README.md) | Drugs@FDA, openFDA drug labels | 4 | Find applications, classes, generic candidates and labels. Summarize matching application records. |
| Research Resources | [Research Resources](../../src/plugins/research-resources/0.1.0/README.md) | Grants.gov, Antibody Registry | 4 | Find public funding opportunities and check antibody identifiers, catalogs and registry counts. |
| Cancer Models | [cBioPortal](../../src/plugins/cancer-models/0.1.0/README.md) | cBioPortal | 3 | Inspect studies, clinical attributes and aggregate mutation and copy number summaries. Check the denominator for each cohort. |
| Chemistry | [Public Chemistry](../../src/plugins/chemistry/0.1.0/README.md) | PubChem, ChEBI, Rhea, BindingDB | 7 | Look up chemical identifiers, assays, safety summaries, ontology links, reactions and reported binding measurements. |
| Human Genetics | [Human Genetics](../../src/plugins/human-genetics/0.1.0/README.md) | GWAS Catalog, FinnGen, BioBank Japan | 4 | Find phenotype, gene, variant, study and trait associations. Keep cohort and reference build with each result. |
| Literature Graph | [OpenAlex](../../src/plugins/openalex/0.3.0/README.md), [arXiv](../../src/plugins/arxiv/0.3.0/README.md) | OpenAlex, arXiv | 7 | Search works, authors, venues and preprints. Traverse incoming and outgoing citations separately and check paper versions. |
| Genomes | [Ensembl Genomes](../../src/plugins/genomes/0.1.0/README.md) | Ensembl REST | 4 | Check gene annotations, cross-references, homology, public reference intervals and predicted consequences. |
| CellGuide | [CELLxGENE CellGuide](../../src/plugins/cellguide/0.1.0/README.md) | CZ CELLxGENE CellGuide | 3 | Review cell types, tissues, published markers and source collections. |
| ZINC | [ZINC22](../../src/plugins/zinc/0.1.0/README.md) | ZINC22 CartBlanche, UCSF SmallWorld | 4 | Check case-sensitive IDs, structures, supplier references and tranche paths. Resume asynchronous queries by task ID. |

## Following a public record

- To verify a citation, use PubMed's `match_citation` and check candidate titles and dates. Pass the accepted identifier to `resolve_article`. A license or archive link alone does not establish that full text is available to this client.
- In OpenAlex, `find_references` follows a paper's bibliography. `find_citing_works` returns later citations. Check work IDs before counting papers.
- For a GEO series or PRIDE project cited by a paper, choose `get_dataset` from the correct server. Check returned accessions and distinguish publication DOIs from dataset DOIs. On multi-ID lookups, check `missing_ids` where available.
- Use `next_cursor` as `cursor` with the same arguments and limit. A locally filtered page can be empty and have a continuation. A pending ZINC search returns a `task_id` for `check_search`. Reuse that task instead of resubmitting the query.

## Access and limitations

- Public quotas are shared at some providers. The existing OpenAlex sign-in option uses the [official OpenAlex service](https://mcp.openalex.org/mcp). Signing in is optional for the public tools.
- Two additional literature plugins are available separately. [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) checks DOI metadata. [Unpaywall](https://unpaywall.org/api/v2) requires a contact email with every DOI. Use an address explicitly supplied for that purpose.
- The plugins use the HTTPS route supplied by the host. They do not choose a DNS resolver, follow arbitrary redirects or retry a denied request outside the managed proxy. Check the provider, declared host and system proxy route if a connection fails.
- These are bounded research lookups. Licensing, release dates, coverage and rate limits depend on the upstream source. Read the specific package guide before comparing records from different datasets. A timeout, a restriction or a pending search does not indicate an empty database.

## Maintaining the shared adapter

The packages are self-contained. Each includes a snapshot of `literature_mcp.py` for request validation, HTTPS and MCP transport. Provider-specific parsing and tests stay with each integration.

For adapter changes, first create new release directories and update `RELEASES` in `sync.py` to point to them. Run `python3 tools/literature/sync.py` before committing. It refuses to overwrite a committed release. From the repository root, check the snapshots and run the offline tests for each affected plugin.

```sh
python3 tools/literature/sync.py --check
python3 tests/run_plugin.py pubmed
```
