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
The guidance spells one model `EC-Earth`.
The Cal-Adapt download tool maps that model to the catalog identifier `EC-Earth3`.
The GUI uses `EC-Earth3`, not `EC-Earth3-Veg`.

The county preset in the download tool lists CNRM-ESM2-1 in place of MIROC6.
The GUI follows the GUP memo and the model-selection page, which list MIROC6.
This difference is not resolved by the sources reviewed here.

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

## GUI implementation

The GUI now uses the five GUPs as the default and only LOCA2 projection set.
The selector offers only the GUP models for LOCA2.
An empty model selection uses all five GUPs.
A selected model outside the GUPs raises a `ValueError`.
The selector shows the published limits below the downscaling method.

Selecting five model names does not select five runs.
Several LOCA2 models have multiple members. [1]
The released `ClimateData` interface has no `member_id()` setter.
The GUI therefore filters the `sim` dimension by exact model and member after the lazy retrieval.
This removes the other members from the Dask graph before calculation.
The backend still opens the stores of the other members.

A live check on November 17, 2026 used monthly `tasmax` for Sacramento County, 2014-2016, SSP3-7.0.
It returned five simulations. MPI-ESM1-2-HR used member `r3i1p1f1`.

## Future work

Add an advanced option for more projections or the full LOCA2 ensemble.
That option must show the runtime cost and keep the GUP limits visible.
Extreme-event users need it, because rare events require larger ensembles. [1, 4]

## Evidence limits

The official Cal-Adapt HTML guidance was fetched directly.
A research agent reviewed the linked memos.
The GUP members were later checked against the live LOCA2 catalog through the GUI.
No separate reduced list attributed to Krantz was verified.
Absence from these sources does not prove that no other relevant publication exists.

## Sources

1. Cal-Adapt, [Selecting Models and Assessing Credibility](https://analytics.cal-adapt.org/scientific-guidance/model-selection.html), modified October 11, 2026.
2. Krantz, Pierce, Goldenson, and Cayan, [Memorandum on Evaluating Global Climate Models for Studying Regional Climate Change in California](https://www.energy.ca.gov/sites/default/files/2022-09/20220907_CDAWG_MemoEvaluating_GCMs_EPC-20-006_Nov2021-ADA.pdf), November 29, 2021.
3. Kalansky, Yao, Pierce, and Cayan, [Memo on General Use Projections](https://www.energy.ca.gov/sites/default/files/2025-07/a_General_Use_Projections_Selection_Process_sept2024_ada.pdf), 2024.
4. Cal-Adapt, [Principle 5: Sub-select data](https://analytics.cal-adapt.org/scientific-guidance/guiding-principles/principle5.html).
