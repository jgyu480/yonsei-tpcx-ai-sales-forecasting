# M3 data generation (PDGF SF1, SF3, SF9, SF10)

The data was generated and checked on an x86 Ubuntu VM. The data itself is licensed by the TPC and is not in the
repository; this folder holds only the scripts and the generation and validation records.

## How it was generated

- `gen_sf.sh <SF>` copies the PDGF command block of [M2/README.md, Section 3](../../M2/README.md) **without changes**
  and only fills in the paths (`J`, `KIT`, output `R`). Seeds and options match the kit driver
  `driver/tpcxai-driver/data_generation.py` (templates on lines 35, 44 and 54; seeds on lines 93, 105 and 116).
- Environment: Ubuntu VM (x86, 4 vCPUs, 7.2 GiB), Temurin JDK 8u432, TPCx-AI kit v2.0.0. This is the environment in
  which SF1 was checked for M2. The Docker generator (`M2/docker/gen_data.sh`) was not used.
- `validate_sf.sh <data root> <log dir> SF...` checks the generated files (below).

```bash
M3/datagen/gen_sf.sh 1     # J and KIT default to the JDK and kit folders; OUT_ROOT is the output root
M3/datagen/validate_sf.sh <data root> <log dir> 1 3 9 10
```

## Scale factor is not data size

Size formulas in the kit's `data-gen/config/tpcxai-schema.xml`:

- customers = `100000 × √SF × TTVF` (line 33), weeks = `max(104, (floor(log10 SF) + 2) × 52)` (line 46)
- orders = `floor(customers × 0.5 × weeks)` (line 68), products = `floor(1000 × √SF)` (line 87),
  stores = `round(√SF + 10)` (line 58), store_dept = stores × 68
- Scoring is always generated with `-sf 1`, so its size is fixed.

| | SF1 | SF3 | SF9 | SF10 |
| --- | --- | --- | --- | --- |
| training orders | 5,200,000 | 9,006,664 | 15,600,000 | 24,665,765 |
| training line items | 32,565,017 | 56,387,690 | 97,680,906 | 154,443,824 |
| **ratio to SF1** | 1 | **1.73** | **3.00** | **4.74** |
| serving orders / line items | 520,000 / 3,261,300 | 900,666 / 5,640,803 | 1,560,000 / 9,773,645 | 2,466,576 / 15,458,093 |
| products / store_dept (training and serving) | 1,000 / 748 | 1,732 / 816 | 3,000 / 884 | 3,162 / 884 |
| training period (order dates) | 104 weeks, 2010-01-04 to 2012-01-01 | same | same | **156 weeks**, 2010-01-04 to 2012-12-30 |
| serving dates | 2012-01-02 to 2013-12-29 | same | same | 2012-12-31 to 2015-12-27 |
| scoring | 520,000 orders, 2012-01-02 to 2013-12-29 | same | same | 520,000 orders, **2012-12-31 to 2014-12-28** |
| disk (CSV) | 944 MB | 1.6 GB | 2.8 GB | 4.4 GB |
| generation time / PDGF peak memory | 1 min 16 s | 1 min 22 s | 1 min 17 s / 3.0 GB | 2 min 14 s / 2.9 GB |

- From SF1 to SF3 and SF9 **only the customers** grow (by √SF; the period stays at two years). SF10 grows both the
  customers (√10) and **the period (two to three years)**, giving 4.74 times the orders, and its serving and scoring
  dates move one year later (`START_YEAR_OFFSET`). The report keeps the two apart.
- Scoring has the same row counts at every SF, but its seed (`1234 + SF`) differs, so the content differs. At SF1 the
  scoring seed equals the serving seed (1235), so serving and scoring have byte-identical order, lineitem, product and
  store_dept files (a result of the kit's rules).
- The kit driver includes `order_weekly_sales` in all three phases, but the README block includes it only for scoring.
  In `tpcxai-generation.xml` (line 532) this table writes `store_dept_labels.csv` only when `includeLabels >= 2`
  (scoring), and no other table refers to it, so the output files are the same.

## Validation results (records/)

| Check | Result | Files |
| --- | --- | --- |
| SF1 reproduction | md5 of all 14 files **matches** the M2 SF1 data | `sf1_reference.md5`, `sf1_md5check.txt` |
| Structure and integrity (SF1, 3, 9, 10) | **all 88 checks passed** | `validation_report.txt` |
| Generation logs | all three PDGF phases end with `All work done`, no exceptions | `gen_sf<SF>.log` (summary without the license text), `gen_sf<SF>.time` |
| Transfer hashes | sha256 of each of the 14 files and of the archive | `sf<SF>.sha256`, `sf<SF>_data.tar.gz.sha256` |

- Checks: logs; 14 files with headers and a final newline (not truncated); row counts equal the schema formulas;
  order IDs consecutive from 1 to N, field counts, empty values and date format; line-item order IDs in range and
  sorted, **at least one line per order**, product IDs in range; scoring `order_labels` IDs match.
- `validation_report_v1.txt` is the first run. The script expected the wrong serving `store_dept` header (serving
  also has a `periods` column), which gave four FAILs; `validation_report.txt` is the full rerun after the fix.
- Three department names (`"BOYS WEAR, 4-6X AND 7-14"`, `"LIQUOR,WINE,BEER"`, `"CANDY, TOBACCO, COOKIES"`) contain
  commas inside quotes. The M2 data is the same and Spark's CSV parser handles them, but take care with awk or cut.

## Transfer to the measurement machine

Each SF was archived with `tar -czf sf<SF>_data.tar.gz -C data sf<SF>`, so it unpacks to
`sf<SF>/{training,serving,scoring}`. Archives: SF3 468 MB, SF9 812 MB, SF10 1.28 GB. SF1 is identical to the M2 data
(`M2/data/sf1`) and was copied from there. On the measurement machine the data goes to `M3/m3data/sf<SF>/` (not in
git) and is checked against `sf<SF>.sha256` before loading.
