# Citation check for README section 7

Checked 2026-11-25. Each entry records the metadata as found at the URL
checked, then how it compares with the README entry. The author checked the
README entries against this file.

How each source was checked:

- **DOI entries.** `https://doi.org/<DOI>` was requested and its redirect
  target recorded. The metadata below is the Crossref record for that DOI
  (`https://api.crossref.org/works/<DOI>`), which is deposited by the
  publisher that registered the DOI.
- **ACM pages** (`dl.acm.org`) answered every request, both scripted and in a
  browser, with a bot-verification page (HTTP 403, "Just a moment..."). That
  check was not bypassed, so for the ACM entries the publisher page itself was
  not read; the DOI redirect and the publisher-deposited Crossref record were.
- **IEEE page** (entry 5) was read in a browser.
- **Entries without a DOI** (7, 8) were checked on the owner's own pages.

## 1. Wiesner et al., Middleware 2021

- URL checked: https://doi.org/10.1145/3464298.3493399 -> 302 to https://dl.acm.org/doi/10.1145/3464298.3493399 (bot check, not read); Crossref record read.
- Title: "Let's wait awhile: how temporal workload shifting can reduce carbon emissions in the cloud" (Crossref stores title and subtitle separately, in this case).
- Authors: Philipp Wiesner; Ilja Behnke; Dominik Scheinert; Kordian Gontarska; Lauritz Thamsen.
- Venue: Proceedings of the 22nd International Middleware Conference (Middleware '21), ACM, pp. 260-272.
- Year: 2021 (published online 2021-12-02).
- DOI: 10.1145/3464298.3493399
- Compared with README: title, authors, venue and year match. README has no DOI or pages.

## 2. Sukprasert et al., EuroSys 2024

- URL checked: https://doi.org/10.1145/3627703.3650079 -> 302 to https://dl.acm.org/doi/10.1145/3627703.3650079 (bot check, not read); Crossref record read.
- Title: "On the Limitations of Carbon-Aware Temporal and Spatial Workload Shifting in the Cloud"
- Authors: Thanathorn Sukprasert; Abel Souza; Noman Bashir; David Irwin; Prashant Shenoy.
- Venue: Proceedings of the Nineteenth European Conference on Computer Systems (EuroSys '24), ACM, pp. 924-941.
- Year: 2024 (published 2024-04-22).
- DOI: 10.1145/3627703.3650079
- Compared with README: title, author order, venue and year match.

## 3. Sukprasert et al., e-Energy 2024

- URL checked: https://doi.org/10.1145/3632775.3661953 -> 302 to https://dl.acm.org/doi/10.1145/3632775.3661953 (bot check, not read); Crossref record read.
- Title: "On the Implications of Choosing Average versus Marginal Carbon Intensity Signals on Carbon-aware Optimizations"
- Authors: Thanathorn Sukprasert; Noman Bashir; Abel Souza; David Irwin; Prashant Shenoy.
- Venue: The 15th ACM International Conference on Future and Sustainable Energy Systems (e-Energy '24), ACM, pp. 422-427.
- Year: 2024 (published online 2024-05-31).
- DOI: 10.1145/3632775.3661953
- Compared with README: **author order differs.** README lists Souza second and Bashir third; the record lists Bashir second and Souza third. Title, venue and year match.

## 4. Hanafy et al., CarbonScaler

- URL checked: https://doi.org/10.1145/3626788 -> 302 to https://dl.acm.org/doi/10.1145/3626788 (bot check, not read); Crossref record read.
- Title: "CarbonScaler: Leveraging Cloud Workload Elasticity for Optimizing Carbon-Efficiency"
- Authors: Walid A. Hanafy; Qianlin Liang; Noman Bashir; David Irwin; Prashant Shenoy.
- Venue: Proceedings of the ACM on Measurement and Analysis of Computing Systems, vol. 7, no. 3, pp. 1-28.
- Year: 2023 (published 2023-12-07).
- DOI: 10.1145/3626788
- Compared with README: title, authors, venue and year match. Separate 2024 records of the same title exist (DOIs 10.1145/3652963.3655048 and 10.1145/3673660.3655048): these are the SIGMETRICS '24 abstract and its Performance Evaluation Review version, not the full paper.

## 5. Radovanovic et al., IEEE Transactions on Power Systems

- URL checked: https://doi.org/10.1109/TPWRS.2022.3173250 -> 302 to https://ieeexplore.ieee.org/document/9770383/ (read in a browser); Crossref record read.
- Title: "Carbon-Aware Computing for Datacenters"
- Authors (Crossref, 15): Ana Radovanović; Ross Koningstein; Ian Schneider; Bokan Chen; Alexandre Duarte; Binz Roy; Diyue Xiao; Maya Haridasan; Patrick Hung; Nick Care; Saurav Talukdar; Eric Mullen; Kendal Smith; MariEllen Cottman; Walfredo Cirne. The IEEE page shows the first six by default.
- Venue: IEEE Transactions on Power Systems, vol. 38, no. 2, pp. 1270-1280.
- Year: 2023 (issue of March 2023; the IEEE page gives "Date of Publication: 06 May 2022" for the online version).
- DOI: 10.1109/TPWRS.2022.3173250
- Compared with README: title, venue and year (2023) match; "et al." is fine.

## 6. Bostandoost et al., algorithm selection

- URL checked: https://doi.org/10.1145/3727200.3727222 -> 302 to https://dl.acm.org/doi/10.1145/3727200.3727222 (bot check, not read); Crossref record read.
- Title: "Data-driven Algorithm Selection for Carbon-Aware Scheduling"
- Authors: Roozbeh Bostandoost; Walid A. Hanafy; Adam Lechowicz; Noman Bashir; Prashant Shenoy; Mohammad Hajiesmaili.
- Venue: ACM SIGEnergy Energy Informatics Review, vol. 4, no. 5, pp. 148-153.
- Year: 2024 (issue dated December 2024; published online 2025-04-17).
- DOI: 10.1145/3727200.3727222
- Compared with README: the README entry had no title, author list or year. The venue matches. All the missing details are above.

## 7. CP-SAT solver, Google OR-Tools

- URLs checked:
  - https://developers.google.com/optimization/cp/cp_solver (page title "CP-SAT Solver | OR-Tools | Google for Developers", "Last updated 2026-11-21 UTC").
  - https://developers.google.com/optimization (home page).
  - https://developers.google.com/optimization/introduction ("About OR-Tools").
  - https://developers.google.com/optimization/support ("Join the discussion", "Last updated 2024-08-28 UTC").
  - https://pypi.org/pypi/ortools/9.15.6755/json (package metadata).
  - https://github.com/google/or-tools (README on branch `stable`; no CITATION file on `main` or `stable`).
- Name: OR-Tools, CP-SAT solver. Version used here: 9.15.6755 (PyPI).
- Author as published: PyPI gives author "Google LLC", licence "Apache 2.0", homepage https://developers.google.com/optimization/.
- DOI: none found.
- Compared with README: **the attribution "L. Perron, F. Didier" was not found on any page checked.** No official page checked gives a recommended citation or author names. The only match for these names in the repository is a 2024 solver-description file for a competition entry (`ortools/flatzinc/challenge/cp-sat-ls-description.txt`, "Davies, T.O., Didier, F., Perron, L. (2024)"), which describes a different component. None of the official pages checked specifies a citation, so the README now cites the software as "Google OR-Tools, Google LLC, v9.15" (the exact version used is 9.15.6755).

## 8. NESO (National Grid ESO), Carbon Intensity Forecast Methodology

- URL checked: https://github.com/carbon-intensity/methodology (the "Official Carbon Intensity repository" according to its README) -> `Carbon Intensity Forecast Methodology.pdf`, https://raw.githubusercontent.com/carbon-intensity/methodology/master/Carbon%20Intensity%20Forecast%20Methodology.pdf (title page read).
- Title: "Carbon Intensity Forecast Methodology"
- Authors (as printed): Dr Alasdair R. W. Bruce, Lyndon Ruff, James Kelloway, Fraser MacMillan (National Grid), Prof Alex Rogers (Department of Computer Science, University of Oxford).
- Publisher: National Grid Electricity System Operator (ESO), now NESO.
- Year: "Issue: January 2021".
- DOI: none.
- Compared with README: title, authors and publisher match. README has no year; the printed issue date is January 2021.

## Summary

| # | Found | Differences from README |
|---|---|---|
| 1 | DOI 10.1145/3464298.3493399 | none |
| 2 | DOI 10.1145/3627703.3650079 | none |
| 3 | DOI 10.1145/3632775.3661953 | author order (Bashir before Souza); README corrected |
| 4 | DOI 10.1145/3626788 | none |
| 5 | DOI 10.1109/TPWRS.2022.3173250 | none |
| 6 | DOI 10.1145/3727200.3727222 | title, authors and year were missing; README now has them (year = issue date, December 2024) |
| 7 | no DOI | "Perron, Didier" attribution not confirmed; README now cites "Google OR-Tools, Google LLC, v9.15" |
| 8 | no DOI | year was missing; README now has January 2021 |

# References cited in the paper only

Checked 2026-12-27 in the same way (doi.org redirect and Crossref record). These entries are not in
the README, except entry 12, which is in both. The author confirmed entries 9 to 12 on
2026-12-30. The notes on what was read or not read describe the automated check before that.

## 9. Federgruen and Groenevelt, Operations Research 1986

- URL checked: https://doi.org/10.1287/opre.34.6.909 -> 302 to https://pubsonline.informs.org/doi/10.1287/opre.34.6.909 (page not read); Crossref record and abstract read.
- Title: "The Greedy Procedure for Resource Allocation Problems: Necessary and Sufficient Conditions for Optimality"
- Authors: Awi Federgruen; Henri Groenevelt.
- Venue: Operations Research, vol. 34, no. 6, pp. 909-918, INFORMS.
- Year: 1986 (December).
- DOI: 10.1287/opre.34.6.909
- Used for: greedy allocation is optimal when the constraints determine a polymatroid and the objective is weakly concave (from the abstract; full text not read).

## 10. Aggoun and Beldiceanu, Mathematical and Computer Modelling 1993

- URL checked: https://doi.org/10.1016/0895-7177(93)90068-a -> 302 to https://linkinghub.elsevier.com/retrieve/pii/089571779390068A (page not read); Crossref record read.
- Title: "Extending chip in order to solve complex scheduling and placement problems"
- Authors: Abderrahmane Aggoun; Nicolas Beldiceanu.
- Venue: Mathematical and Computer Modelling, vol. 17, no. 7, pp. 57-73, Elsevier.
- Year: 1993 (April).
- DOI: 10.1016/0895-7177(93)90068-A
- Used for: the origin of the cumulative constraint. Neither the abstract nor the full text was available to the automated check; this statement rests on the author's confirmation.

## 11. Terbrack and Claus, Computers & Industrial Engineering 2025

- URL checked: https://doi.org/10.1016/j.cie.2025.111065 -> 302 to https://linkinghub.elsevier.com/retrieve/pii/S0360835225002116 (page not read); Crossref record read, abstract read in the OpenAlex record.
- Title: "The generalized energy-aware flexible job shop scheduling model: A constraint programming approach"
- Authors: Hajo Terbrack; Thorsten Claus.
- Venue: Computers & Industrial Engineering, vol. 204, article 111065, Elsevier.
- Year: 2025 (June).
- DOI: 10.1016/j.cie.2025.111065
- Used for: a constraint-programming model of flexible job shops with energy cost, peak demand and emissions as objectives (from the abstract; full text not read).

## 12. Weng et al., NSDI 2022

Checked 2026-12-29.

- URL checked: https://github.com/alibaba/clusterdata/tree/master/cluster-trace-gpu-v2020 (README of the trace; its BibTeX entry read). The USENIX page and dblp refused automated access and were not read.
- Title: "MLaaS in the Wild: Workload Analysis and Scheduling in Large-Scale Heterogeneous GPU Clusters"
- Authors: Qizhen Weng; Wencong Xiao; Yinghao Yu; Wei Wang; Cheng Wang; Jian He; Yong Li; Liping Zhang; Wei Lin; Yu Ding.
- Venue: 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22). Page numbers are not in that entry and are left out.
- Year: 2022.
- DOI: none given.
- Used for: the source of the cluster trace (README and paper). The paper itself was not read.
