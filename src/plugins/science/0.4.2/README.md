# Science

Science adds a research workbench and one offline analysis server to Ash Agent Window. It reads a selected dataset and creates a new report folder beside it.

## Upgrading from 0.3.0

Literature search is optional. Install **Crossref** separately to continue searching by topic or DOI. OpenAlex, arXiv, PubMed and Unpaywall are independent alternatives for their respective data. Add the standalone **Literature Review** skill to synthesize papers. The workbench drafts requests for available plugins. It never installs them or grants their permissions.

## Try it

Import the complete ZIP from Customize → Add → Import plugin or skill. Enable the plugin and review the permissions. Restart Ash if the tools have not appeared yet. Local ZIP launchers require Python 3.9+ on the Unix host PATH. The marketplace runtime targets Python 3.13. In Agent Window, open Chat and select **Science** in the sidebar. The sidebar customization dialog controls pinning and order. Use **Start chat** for a blank Science draft, or select one of the task cards. Choose a local CSV or TSV, enter a research topic or DOI, or select a report folder and the original dataset. Each action creates an editable draft in Ash Chat. Review the draft before sending. The page is hidden in Code and the standalone IDE.

Example requests

- Compare the distribution of irradiance across stations in the selected CSV.
- Plot power against irradiance and report the correlation and excluded rows.
- Create a 3D plot of irradiance, panel temperature and output power.
- Find three papers on solar irradiance measurement and verify the DOI of the closest match.

The model receives file paths, column names, counts, group labels and statistics. The offline 3D viewer embeds up to 2,000 measured triples in its HTML. Treat exported reports as research data. The tools accept no arbitrary programs. The local server works offline. Search requests use the permissions and data policies of the chosen plugin.

## Reproduce a run

Reports support English and Simplified Chinese. Open report.html in each new science-* directory. All reports include run.json and analysis.py. Static reports also include figure.svg. The interactive 3D report supports pointer and keyboard rotation, zoom and reset without external scripts. Each axis uses its own scale and a constant axis is centered. The input stays in place. Ask Science to verify the report against the original dataset. The verify_report tool uses the installed implementation without executing saved code. To reproduce independently from a trusted report directory, use the recorded Python version and the original data.

    python3 -I analysis.py "/path/to/original.csv"

The script compares the input SHA-256, format, recalculated results and rendered SVG or interactive HTML against the saved run. It never executes instructions from run.json. This check establishes repeatability only. Authenticity and statistical interpretation require separate review.

## Data contract

Use UTF-8 CSV or TSV with a unique header row, up to 16 MiB, 80 columns, 200,000 data rows and 1 million cells. Blank lines are skipped. Surrounding whitespace is trimmed. Values use floating-point decimal or scientific notation. Missing selected fields are excluded first, followed by nonnumeric and nonfinite measurements. Groups use up to 24 distinct text labels. The plot shows means and observed ranges. Scatter plots show up to 2,000 evenly spaced observations in input order. Pearson correlation and sample statistics use every complete pair. Histogram bins have equal width, with left edges included and the final right edge included.

The standard library server uses newline-delimited JSON-RPC on stdin and stdout. Managed hosts can invoke the executable with Python in isolated mode. Local runs do not provision a virtual machine or submit remote jobs.
