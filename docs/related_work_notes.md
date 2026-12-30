# Related work notes

Read 2026-11-26 from the papers themselves (versions listed per entry; DOIs
and published metadata are in `docs/citations.md`). Summaries are paraphrased.

**Our thesis at the time of reading** (version 0.1): CP-SAT beats greedy only under
capacity contention plus slack; ~0 otherwise; never worse. Later results narrowed it:
a time-limited CP-SAT run can be worse than greedy, and most of the advantage
disappears against stronger heuristics and when jobs arrive online (see README).

The question each note answers: does this paper already show that thesis?
None does. All five schedule each job (or each application) on its own, or
study upper bounds of shifting, with no shared capacity across jobs in the
temporal analysis, and none compares an exact multi-job scheduler with a greedy
one. Details below.

## 1. Bostandoost et al., "Data-driven Algorithm Selection for Carbon-Aware Scheduling" (HotCarbon '24; ACM SIGEnergy EIR)

Version read: author PDF, https://noman-bashir.github.io/assets/pdf/HotCarbon-2024-Meta-Algorithms.pdf
(identical text in NSF PAR, https://par.nsf.gov/servlets/purl/10537356). Note: arXiv 2409.08641,
which a web search attributed to this title, is an unrelated job-shop paper by other authors.

- **Problem.** One interruptible batch job at a time, of unknown but bounded
  length, with a deadline; each pause or resume costs extra carbon (checkpoint
  overhead). Online: the scheduler decides slot by slot.
- **Algorithms.** Single- and double-threshold online policies, a
  Wiesner-style "pick the cheapest predicted slots" policy, and carbon-agnostic
  execution; then FTL, a follow-the-leader meta-algorithm that picks, per job,
  the policy that did best on past jobs of similar predicted length.
- **Data and setup.** Hourly average intensity for five regions (Electricity
  Maps, 2020-2022), synthetic forecast and job-length errors, deadlines of one
  to four days.
- **Findings.** No single policy is best everywhere; FTL beats the best fixed
  policy on average; longer deadlines raise savings.
- **No shared capacity**, no multi-job interaction, no exact solver.
- **Differs from ours.** Their difficulty is online uncertainty about job
  length and intensity for a single job. Ours is the offline combinatorial
  interaction of many non-preemptive jobs competing for a shared capacity,
  and whether an exact solver beats greedy there. **Does not show our thesis.**

## 2. Sukprasert, Souza, Bashir, Irwin, Shenoy, "On the Limitations of Carbon-Aware Temporal and Spatial Workload Shifting in the Cloud" (EuroSys '24)

Version read: arXiv 2306.06502v2.

- **Problem.** Upper bounds on carbon reduction from shifting single jobs in
  time (defer, and optionally interrupt) and in space, across 123 regions,
  assuming perfect knowledge of future intensity and job length.
- **Temporal method.** Per job: a deferrable job takes the contiguous window
  with the lowest summed intensity; an interruptible one takes the k cheapest
  slots. No resource limits in the temporal analysis; capacity (idle capacity
  per region) appears only in the spatial analysis.
- **Findings.** Practical reductions are limited and far below the ideal; a
  realistic one-day slack gives much less than very long slacks; simple
  policies capture most of the benefit; relative to carbon-agnostic
  scheduling, the benefit shrinks as the grid gets greener; resource
  constraints, long jobs and forecast errors reduce the bound further.
- **Differs from ours.** They bound what per-job shifting can achieve; we
  measure, on GB data, when an exact scheduler for many jobs under a shared
  capacity limit beats a greedy scheduler. Their "simple policies are enough"
  matches our null result where capacity does not bind; they do not test the
  contended case. Their greener-grid what-if motivates our stage 2.4
  sensitivity. **Does not show our thesis.**

## 3. Sukprasert, Bashir, Souza, Irwin, Shenoy, "On the Implications of Choosing Average versus Marginal Carbon Intensity Signals on Carbon-aware Optimizations" (e-Energy '24)

Version read: NSF PAR, https://par.nsf.gov/servlets/purl/10540378.

- **Problem.** Whether the average or the marginal intensity signal should
  drive carbon-aware decisions, across 65 regions (2022).
- **Method.** Compares the two signals statistically, and schedules one-hour
  jobs with a one-day slack using a Wiesner-style suspend-resume policy
  (k cheapest slots, perfect knowledge) and a greenest-region spatial policy.
- **Findings.** The signals differ statistically and correlate weakly; a
  schedule optimised for one can raise emissions measured with the other;
  incentives differ by region.
- **Differs from ours.** It is about the signal, not the scheduler. It
  supports our stated limitation: every result here uses the NESO average
  signal and may not hold under a marginal signal. **Does not show our thesis.**

## 4. Wiesner, Behnke, Scheinert, Gontarska, Thamsen, "Let's Wait Awhile: How Temporal Workload Shifting Can Reduce Carbon Emissions in the Cloud" (Middleware '21)

Version read: arXiv 2110.13234v1.

- **Problem.** Potential of temporal shifting for delay-tolerant jobs in four
  regions (Germany, Great Britain, France, California; 2020), simulated on a
  single node.
- **Scenarios.** (I) a nightly 30-minute non-interruptible job with a growing
  window around 1 am; (II) a machine-learning project of long jobs with
  next-workday or semi-weekly deadlines.
- **Strategies (scenario II).** *Interrupting*: run the job in the individual
  30-minute slots with the lowest forecast intensity before the deadline.
  *Non-interrupting*: run it in the contiguous window with the lowest average
  forecast intensity. Each job is scheduled independently; forecasts are the
  observed series plus synthetic noise.
- **Findings.** Savings grow with the flexibility window and differ by region;
  interrupting saves more than non-interrupting; forecast noise hurts
  interrupting more.
- **Limitation stated by the authors:** no resource constraints, such as the
  available capacity at a given time, were modelled.
- **Differs from ours.** Their non-interrupting strategy is per-job cheapest
  window, which is what our greedy does when capacity never binds; we add the
  shared capacity they leave out and compare greedy with an exact solver. We
  re-implement both strategies as a baseline (stage 2.3), from the paper text
  only (their public code was not consulted). **Does not show our thesis.**

## 5. Hanafy, Liang, Bashir, Irwin, Shenoy, "CarbonScaler: Leveraging Cloud Workload Elasticity for Optimizing Carbon-Efficiency" (POMACS / SIGMETRICS '24)

Version read: arXiv 2302.08681v2.

- **Problem.** One elastic batch application at a time: vary its server count
  between a minimum and a maximum over time, using its marginal-capacity
  (scaling) curve and the intensity forecast, so the work finishes by a
  completion time (zero or positive slack) with the least carbon.
- **Algorithm.** Greedy marginal allocation (add servers where work per unit
  carbon is highest); the paper proves it optimal for this single-application
  problem (appendix A). Prototype on Kubernetes plus a simulator.
- **Findings.** Large savings over carbon-agnostic execution and over
  suspend-resume, and smaller gains over the best static scale.
- **Scope.** Each application is scaled independently; a cluster-wide version
  with resource pressure is named as future work.
- **Differs from ours.** Their greedy is provably optimal because there is no
  contention between applications. Ours studies exactly that contention:
  fixed-size, non-preemptive jobs sharing a capacity limit, where greedy is
  not optimal, and measures how far from optimal it is. **Does not show our
  thesis.**

## How our thesis differs, in one paragraph

Prior work schedules one job or one application at a time (Wiesner;
Bostandoost; CarbonScaler; the temporal part of Sukprasert EuroSys) or bounds
the benefit of shifting without shared capacity. In that setting a per-job
greedy choice is already optimal (Wiesner's non-interrupting strategy,
CarbonScaler's proof). Our question starts where they stop: many fixed-size,
non-preemptive jobs sharing a capacity limit. There, greedy is no longer
optimal, and we measure when an exact CP-SAT scheduler helps: only when
capacity is contended and jobs have slack; about zero otherwise; and never
worse than greedy when CP-SAT proves optimality (confirmed in every paired
instance of Experiment B, both seasons). At larger scale with the job mix and
two resources (Experiment D), time-limited CP-SAT schedules were sometimes
worse than greedy; see `results/SUMMARY.md`.
