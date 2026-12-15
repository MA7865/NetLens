# Network Watch — Remaining Work to Meet P9 Requirements

## 1. Our objective

Adapt the existing Network Watch project to meet:

**P9 — Identifying Applications in Encrypted Traffic**

Research question:

*How many packets from the start of a network flow are needed to identify the application at 90% accuracy?*

We will keep the existing Network Watch dashboard, packet monitoring, map, alerts and privacy analysis.

We will add a separate P9 experiment module. We do NOT need to rebuild the existing project.

---

## 2. Final project structure

Add the following folder to the existing repository:

```text
Network-Watch/
│
├── app.py
├── capture.py
├── store.py
├── enrich.py
├── analyze.py
├── run_backend.py
│
├── pages/
│
├── p9/
│   ├── captures/
│   │   ├── youtube.pcap
│   │   ├── spotify.pcap
│   │   ├── discord.pcap
│   │   └── onedrive.pcap
│   │
│   ├── public_dataset/
│   │
│   ├── extract_features.py
│   ├── train_model.py
│   ├── run_experiments.py
│   └── results/
│
└── requirements.txt
```

The P9 scripts will operate independently of the existing dashboard.

## 3. Work division

### MEMBER A — Existing capture system and P9 integration

**Main responsibility: Make sure we have usable packet-level data.**

1. Keep the existing `capture.py` and live dashboard working.
2. Create or use a separate packet-capture script for P9.
3. Capture packets into PCAP files using Scapy or Wireshark.
4. Make sure each capture can be associated with its correct application label.
5. Check that the captures contain encrypted traffic and packet timestamps.
6. Test that the P9 feature-extraction script can read the PCAP files.

**Important:** Do not replace the existing 5-second flow aggregation. The P9 packet-capture process should be separate.

**Deliverables:**
- Packet-level capture script, if needed.
- Verified PCAP files.
- Working integration with the P9 scripts.

### MEMBER B — Application captures and public dataset

**Main responsibility: Collect labelled traffic.**

1. Select at least four applications.
2. Capture traffic from each application separately.
3. Avoid using multiple applications simultaneously during labelled capture sessions.
4. Save the captures with clear names:
   - youtube.pcap
   - spotify.pcap
   - discord.pcap
   - onedrive.pcap
5. Download one suitable public dataset containing labelled application traffic.
6. Record the dataset name, source, labels and citation.
7. Organise the captures and dataset in the `p9` folder.

**Deliverables:**
- At least four labelled application captures.
- One public dataset.
- A short dataset description.

### MEMBER C — Feature extraction and machine learning

**Main responsibility: Identify applications from their first N packets.**

1. Read the PCAP files and extract individual flows.
2. Identify the first N packets of each flow.
3. Extract features such as:
   - Packet lengths.
   - Packet direction.
   - Inter-arrival times.
   - Transport protocol.
4. Create a labelled feature dataset.
5. Train a Random Forest classifier.
6. Evaluate the classifier using training and testing data.
7. Generate:
   - Accuracy results.
   - Confusion matrix.
   - Packet-count versus accuracy graph.
   - Results table.

**Deliverables:**
- `extract_features.py`
- `train_model.py`
- Experiment results and graphs.

---

## 4. P9 experiment — what we will actually test

Our main experiment will use different numbers of initial packets.

| Experiment | Initial packets used |
|---|---:|
| 1 | 1 |
| 2 | 2 |
| 3 | 3 |
| 4 | 5 |
| 5 | 10 |
| 6 | 15 |

For each experiment, the classifier will attempt to identify the application using only the first N packets of each flow.

We will measure classification accuracy.

**Main result:** Determine the smallest number of initial packets at which the classifier achieves at least 90% accuracy.

If 90% is not achieved, report the highest accuracy obtained honestly.

### Second experimental setting

To satisfy the requirement to vary two settings, we will compare four feature configurations:

| Configuration | Features |
|---|---|
| F1 | Packet lengths only |
| F2 | Packet lengths + direction |
| F3 | Packet lengths + inter-arrival times |
| F4 | Packet lengths + direction + inter-arrival times |

This will help us investigate whether adding timing and direction information improves identification.

### Repetitions

- Repeat each experiment at least five times.
- Use different random seeds for the train/test split.
- Keep the test data independent of training data.
- Do not allow packets from the same capture session to leak into both training and testing sets.

---

## 5. Improvement over baseline

Our baseline will be the classifier using packet lengths only.

Our proposed improvement will add packet direction and inter-arrival timing features.

We will compare:

- Baseline accuracy.
- Improved accuracy.
- Number of packets needed to reach 90%.
- Whether the improvement reduces the number of packets needed.

---

## 6. Fault diagnosis requirement

We also need one fault, diagnosis, correction and verification sequence.

A simple controlled fault for our capture setup:

1. Start the capture with an incorrect network interface selected.
2. Observe that no expected packets are captured.
3. Diagnose the interface-selection problem.
4. Select the correct network interface.
5. Capture again.
6. Verify that packets and flows are now recorded correctly.

Document the sequence with screenshots and observations.

---

## 7. What we do NOT need to build

To keep the work manageable:

- No deep learning model is required.
- No neural network is required.
- No new frontend is required for P9.
- No cloud database is required for the P9 experiment.
- No changes to the existing map are required.
- No changes to the existing alert system are required.
- No need to replace the existing capture backend.
- No need to retrain a model from scratch using a massive dataset.

A basic Random Forest classifier is sufficient as a starting point.

---

## 8. Final submission evidence

We must prepare:

1. Working Network Watch dashboard.
2. Four or more labelled application captures.
3. One public dataset and its source.
4. Python feature-extraction scripts.
5. Python classification scripts.
6. Accuracy results and graphs.
7. Confusion matrix.
8. Five-repeat experiment results.
9. Baseline versus improved model comparison.
10. Fault diagnosis and recovery evidence.
11. Final report and demonstration video.

## 9. Final checklist

- [ ] Existing Network Watch still works.
- [ ] At least four applications captured separately.
- [ ] Public labelled dataset downloaded.
- [ ] PCAP files contain usable packet-level information.
- [ ] First-N-packet feature extraction works.
- [ ] Random Forest classifier works.
- [ ] Six packet-count settings tested.
- [ ] Four feature configurations tested.
- [ ] Each experiment repeated at least five times.
- [ ] Accuracy graph generated.
- [ ] 90% accuracy threshold investigated.
- [ ] Baseline and improvement compared.
- [ ] One fault diagnosed and corrected.
- [ ] Report and demonstration video completed.

**Our priority:** Get the labelled PCAP files first, then build the feature extractor and classifier. Do not spend more time expanding the dashboard until the P9 experiment works.