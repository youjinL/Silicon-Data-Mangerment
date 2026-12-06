# Silicon Data Manager

Plan wafer tests by project and stage, collect original ATE text files, inspect parser results and export package-to-die provenance.

## Run on Linux

On your Linux desktop, open a terminal in the project directory. Start the application with Python 3.10 or later:

```sh
python3 server.py
```

Open **http://127.0.0.1:8765** in a browser on the same desktop. Keep the terminal open while using the application. Press **Ctrl+C** in that terminal to stop it.

By default, the application stores the database and raw files in `./silicon-data`. The first launch creates the **Orion AX1** demo project. To start with an empty workspace, use `python3 server.py --empty` on the first launch. To reopen your workspace, run the same command from the same directory or specify its location with `--data-dir`. To back it up, stop the application and copy the entire data directory.

## Working with wafers

- Use the plus in Project explorer to create a project. Project settings edits project and stage names, adds intermediate stages and changes stage order.
- Open a stage and choose **Add wafers**. Enter a single wafer ID or create a numbered range in a lot. Planned dates can be entered before manufacture.
- Click a schedule row's date area to update milestones. Dashed bars show the planned interval, tick marks locate planned milestones and solid bars show actual progress. Choose **Full plan** to fit the entire schedule, or jump to a date using the calendar control. Filter by lot, status or wafer name.
- Open a wafer or choose **Import TXT** on the schedule. Each distinct upload creates a test record. Equipment fields initially contain `default`. Data collected means the original bytes are archived. A parser can be connected later.
- In the wafer view select a test record and open a measurement group to inspect its rows. Use **Raw TXT** to download the original.
- To map a stack, open its record and choose **+** in Traceability. Enter the stack ID, choose a source test record, then enter the source die ID. Repeat for each die. On the package record, link the package ID to the same stack ID on the same stacking test record. Matching is case-sensitive.
- Choose an entity in Traceability and click **Export ZIP**. The ZIP contains the selected record and each distinct reachable upstream record. The manifest preserves the package, stack and die IDs. Raw files contain whole wafers. Select **Entire record** to include all of its source entities.

## Parser adapter contract

Start with `--parser /path/to/adapter.py` to invoke a trusted external Python adapter after every import. The service calls:

```text
python adapter.py --record RECORD_ID --url http://127.0.0.1:PORT
```

A separate process can also call the HTTP endpoints without configuring an adapter. Supply JSON with content type `application/json` for write operations. The interface is local to the workstation.

| Operation | HTTP endpoint |
| --- | --- |
| Read record metadata and wafer identity | GET /api/record?id=RECORD_ID |
| Fetch raw bytes | GET /api/raw?id=RECORD_ID |
| List potential source records | GET /api/sources?project=PROJECT_ID |
| Inspect known entity IDs and links | GET /api/trace?id=RECORD_ID |
| Replace parsed groups and parser-owned links | POST /api/results |
| Report a failure | POST /api/parser-error |
| Start the configured adapter again | POST /api/retry |
| Read group counts and outcomes | GET /api/groups?id=RECORD_ID |
| Read up to 100 rows | GET /api/group?id=GROUP_ID&offset=0 |

Example result publication for a stacking record. Substitute existing record IDs in the same project:

```json
{
  "record": 42,
  "groups": [
    {
      "name": "Pin continuity",
      "rows": [
        {"Die ID": "D017", "X": 4, "Y": 9, "Item": "VDD continuity", "Value": -0.64, "Unit": "V", "Result": "Pass"}
      ]
    }
  ],
  "links": [
    {"kind": "Stack", "label": "S004", "source_record": 37, "source_kind": "Die", "source_label": "D017"}
  ]
}
```

Rows accept additional named fields. `Result` or `result` supplies the group outcome counts. Entity kinds are `Package`, `Stack`, `Die` and `Unit`. The last supports custom stages. Send the complete result set for a record on every publication. Failed validation rolls the transaction back. To report an error, send `{"record":42,"error":"Unrecognized test header"}`. The original archive stays available. An adapter must publish success or failure before it exits. A run has a one-hour timeout.

## Verification

Run `python3 -m unittest discover -s tests -v` from the repository root. Tests launch an isolated loopback service using temporary storage.

The implementation scope, lifecycle rules and data model are in [DEVELOPMENT.md](DEVELOPMENT.md).

