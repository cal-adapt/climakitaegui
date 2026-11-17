# Reduced LOCA2-Hybrid ensembles

Research date: November 17, 2026.

## Findings

The sources distinguish model screening from selecting a smaller set of simulation runs.

Krantz and coauthors evaluated GCM skill for California downscaling.
Cal-Adapt cites that evaluation as the basis for the available models.
It does not describe that evaluation as a universal reduced simulation preset. [1, 2]

Cal-Adapt also documents five General Use Projections (GUPs).
The GUP selection memo has different authors: Kalansky, Yao, Pierce, and Cayan. [1, 3]
These runs provide a starting set when users cannot perform context-specific ensemble selection.
Cal-Adapt still advises using as many models and members as possible. [1]

## Published GUP runs

| Model name in guidance | Member |
|---|---|
| ACCESS-CM2 | r1i1p1f1 |
| MPI-ESM1-2-HR | r3i1p1f1 |
| EC-Earth | r1i1p1f1 |
| FGOALS-g3 | r1i1p1f1 |
| MIROC6 | r1i1p1f1 |

Source: the official model-selection page and its linked GUP memo. [1, 3]
The guidance spells one model `EC-Earth`; catalog identifiers must be checked before implementing a preset.
Do not silently substitute a related model or another member.

The evaluation used SSP3-7.0 and mid-century changes during 2045-2074.
The historical reference was 1950-2014.
The selected runs cover changes in statewide annual Tmax and precipitation.
Local wind changes require a broader evaluation. [1]

## Limits

- The GUPs are a minimum starting set, not a universal best-model ranking. [1]
- Coverage is not guaranteed for other locations, periods, SSPs, or metrics. [1]
- Fixed-warming-level coverage was not established by the sources reviewed here.
- Extreme-event applications should avoid sub-sampling where possible. Rare events require larger ensembles. [1, 4]
- Model weighting matters when different models have different numbers of members. [1]
- Custom subsets need a documented method and comparison with the full distribution. [4]
- Cal-Adapt generally cites 5-10 models as a minimum, with application-specific exceptions. This is not a universal simulation cap. [4]

## GUI recommendation

Do not impose a mandatory numerical cap based on these sources.
Keep full-ensemble access available.
Consider an explicitly selected GUP preset, with its published limits beside the control.
Do not label it "best" or apply it silently to extreme-event calculations.

Selecting five model names does not select five runs.
Each GUP specifies a model and a member.
Several LOCA2 models have multiple members. [1]
The current GUI adapter exposes `source_id`, but no member selector.
The released `ClimateData` interface also has no `member_id()` setter.
These observations come from the installed 1.6.0 interface, not the scientific guidance.

A preset must select the exact members before expensive warming calculations.
Filtering the final warming result cannot establish an equivalent retrieval-cost reduction.
Public backend support for early member selection must be checked before implementation.
No preset or automatic limit was implemented during this research.

## Evidence limits

The official Cal-Adapt HTML guidance was fetched directly.
A research agent reviewed the linked memos.
The list was not verified against the live LOCA2 catalog during this research.
No separate reduced list attributed to Krantz was verified.
Absence from these sources does not prove that no other relevant publication exists.

## Sources

1. Cal-Adapt, [Selecting Models and Assessing Credibility](https://analytics.cal-adapt.org/scientific-guidance/model-selection.html), modified October 11, 2026.
2. Krantz, Pierce, Goldenson, and Cayan, [Memorandum on Evaluating Global Climate Models for Studying Regional Climate Change in California](https://www.energy.ca.gov/sites/default/files/2022-09/20220907_CDAWG_MemoEvaluating_GCMs_EPC-20-006_Nov2021-ADA.pdf), November 29, 2021.
3. Kalansky, Yao, Pierce, and Cayan, [Memo on General Use Projections](https://www.energy.ca.gov/sites/default/files/2025-07/a_General_Use_Projections_Selection_Process_sept2024_ada.pdf), 2024.
4. Cal-Adapt, [Principle 5: Sub-select data](https://analytics.cal-adapt.org/scientific-guidance/guiding-principles/principle5.html).
