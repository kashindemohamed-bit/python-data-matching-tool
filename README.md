# Intelligent Data Matching Tool

Version 2.1 — an independent Streamlit portfolio project for comparing two datasets and reviewing potential record matches.

[![Live Demo](https://img.shields.io/badge/Live_Demo-Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](https://intelligent-data-matching.streamlit.app)

Explore the live application using fictional sample datasets. No local installation is required.

## Run locally

Use Python 3.12 or a compatible environment:

```bash
python -m pip install streamlit pandas rapidfuzz openpyxl pytest
python -m pytest -q
python -m streamlit run app.py
```

Select **Try sample data** to get started with fictional records. The 14-row sample should produce 3 confirmed matches, 3 potential matches, 7 review-required rows and 1 no match. Alternatively upload two CSV or XLSX files, select the name and date-of-birth columns, set the matching options and click **Run matching**. A distinct reference ID column is optional.

## Matching rules

Names are normalized for punctuation, case and spacing. Exact normalized token sets (including reordered names, retaining token multiplicity) receive 100. Other names are compared using normalized Indel similarity across the full string and sorted tokens. RapidFuzz accelerates this calculation; the Python fallback computes the same Indel similarity.

DOB scores are 100 for exact dates and decrease by 10 points per day within the chosen tolerance. Missing, invalid or out-of-tolerance dates score zero. The weighted score is not a probability of identity.

- Confirmed Match: equivalent normalized names and exact DOB, meeting threshold, without detected competing candidates or duplicate concerns.
- Potential Match: sufficient evidence but a name variation or near-date difference.
- Review Required: strong name evidence but missing/invalid/out-of-tolerance DOB, ambiguity, duplicate name/DOB, duplicate reference ID, repeated source or many-to-one suggestion; missing source name also requires review.
- No Match: insufficient evidence. Alternative candidates may still appear in the candidate list.

All results preserve source columns and provide the review reason. Overlapping output labels are renamed only when necessary. Separate repeated-input, reference-duplicate and shared-reference flags make overlapping issues visible. The formatted Excel export includes Results, Candidates, Settings and Summary sheets with filters, frozen headers and colored classification cells. Use Prepare formatted Excel before downloading. Neither application nor engine modifies or merges input records.

## Structure

- `app.py`: Streamlit UI, file import/export, column mapping and configurable rules.
- `matcher.py`: independent matching and duplicate-checking engine.
- `reporting.py`: collision-safe output columns, CSV safety, formatted Excel reporting.
- `benchmark.py`: reproducible synthetic performance and validation benchmarks.
- `tests/`: automated tests for matching, duplicate indicators and reporting.
- `.streamlit/config.toml`: coordinated light dashboard theme.
- `sample_data/`: synthetic input and reference CSV files.

## Performance & Validation

The Intelligent Data Matching Tool has been evaluated using reproducible synthetic datasets with known reference matches.

### Benchmark Results

| Metric | Small Test | Medium Test | Large Test |
|---|---:|---:|---:|
| Input Records | 100 | 500 | 1,000 |
| Reference Records | 100 | 500 | 1,000 |
| Possible Comparisons | 10,000 | 250,000 | 1,000,000 |
| Processing Time | 0.0544s | 1.3163s | 5.0671s |
| Candidate Precision | 94.44% | 94.65% | 94.44% |
| Candidate Recall | 100% | 100% | 100% |
| Confirmed Match Precision | 100% | 100% | 100% |
| Expected Review Flag Rate | 100% | 100% | 100% |
| Missed Correct Candidates | 0 | 0 | 0 |

### Benchmark Highlights

- Processed one million possible record comparisons in approximately five seconds.
- Evaluated 1,600 input records across three synthetic benchmark runs.
- Completed 1.26 million possible record comparisons.
- Achieved 94.51% combined candidate precision.
- Successfully retrieved all 1,360 known reference matches.
- Correctly classified all 720 confirmed matches.
- Flagged all 320 deliberately constructed review cases.
- Identified 80 reference duplicate flags across benchmark runs.

Benchmarks were conducted on a MacBook Pro using Python 3.12 and RapidFuzz 4.0.1.

Processing times exclude file loading, dashboard rendering and report generation. These results are based on synthetic datasets and do not represent guaranteed accuracy on production data.

### Automated Testing

The project includes 17 automated tests covering:

- Exact and fuzzy name matching
- Name normalization and reordered names
- Date-of-birth validation
- Configurable matching weights
- Duplicate record detection
- Ambiguous candidate handling
- Missing and invalid data
- Output column collision handling
- Excel report formatting
- Spreadsheet formula injection prevention

Run the automated tests:

```bash
python -m pytest -v
```

### Reproduce the Benchmarks

The included benchmarking script generates synthetic datasets with known reference matches.

```bash
python benchmark.py --size 100
python benchmark.py --size 500
python benchmark.py --size 1000
```

## Future Development

- Advanced candidate blocking and indexing
- Large-scale dataset matching
- Parallel processing
- Extended matching criteria
- Enhanced review workflows

## Scope and Privacy

This prototype compares every input/reference pair and restricts runs to 1 million comparisons. It is not a production identity-resolution system.

Use only fictional or synthetic data when interacting with the public demonstration. No sensitive or employer-owned data, internal system connections or confidential source code should be published or uploaded.

Review all matches before using results. Dates are parsed as ISO or the selected DMY/MDY order. Use dates with four-digit years.

---

**Developed by Kashinde Mohamedi Hassani**

Data Analytics | Business Intelligence | Digital Solutions

[GitHub Profile](https://github.com/kashindemohamed-bit) | [LinkedIn](https://www.linkedin.com/in/kashinde-mohamedi-32539a84/)
