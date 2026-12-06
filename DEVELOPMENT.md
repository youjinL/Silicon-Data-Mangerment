# Silicon Data Manager

## Product and deployment

Silicon Data Manager is a single-user, English-language workbench for planning wafer tests, archiving ATE text files and tracing packaged silicon back to its source dies. The Python service and browser run on the same Linux desktop. Python 3.10 or later and its standard library are sufficient. The server binds to loopback. Assets, database and archive are local.

## Workspace

The left rail contains projects and their ordered testing stages. New projects start with KGD, KGS and KGP. Users can add, rename and reorder stages. Database IDs preserve relationships across renames and reordering. Lots and wafers appear in the selected stage's schedule. A lot name is unique within a stage and a wafer label is unique within a lot. Batch creation supports numbered wafers and a shared initial plan.

The stage page opens on the schedule. Summary counts, lot and status filters, wafer search and a date window let an engineer locate a particular wafer. Rows are grouped by lot. The date grid keeps row identities aligned during horizontal scrolling. Each row shows planned milestones, actual progress and an entry to edit dates. Navigation reaches the entire planned interval. The wafer detail page includes identity, dates, test history, equipment, archive time, parser state, test groups and source relationships. Each test group opens its measurement rows. The project tree stays available on both pages.

## Visual design

Use a low-glare instrument workspace with a light blue-gray rail fading from #e8f1f4 to #f6f9fa, pale blue-gray canvas (#f3f6f8), white working surface (#ffffff), dark ink (#193246) and teal action color (#08776f). Use a local system sans-serif stack with tabular digits for the schedule. Use slate, amber, blue and teal for the four lifecycle states, with text labels beside color indicators. Keep the time grid as the largest element. Use icons on controls with accessible names, visible focus and keyboard-operable forms. Keep text to labels, operational feedback and meaningful empty states.

    Project / stages | Stage header and actions
                     | Lifecycle counts
                     | Schedule controls
                     | Lot / wafer / status | Calendar

    Project / stages | Wafer identity and schedule
                     | Test record selector and equipment
                     | Measurement groups | Package / stack / die lineage

## Dates and lifecycle

Each wafer has planned and actual dates for manufacture completion, test start and test completion, plus a planned collection date. Store dates in ISO calendar format and validate chronological order separately for plans and actuals. Record actual collection from the server clock on successful archive import. Archive timestamps use UTC. Preserve the plan as actuals arrive. Users can revise the plan. Status is derived in this order:

1. **Data collected** when at least one raw test record exists.
2. **Awaiting collection** once testing starts, including ongoing testing and the interval after test completion.
3. **Awaiting test** after manufacture completes.
4. **Awaiting manufacture** before any actual milestone.

Display actual test dates independently so users can distinguish ongoing and finished tests within Awaiting collection.

## Storage and import

Use SQLite with foreign keys and short transactions. Store projects, stages, lots, wafers, test records, measurement groups and trace entities separately. Retests create immutable raw records. The detail page initially selects the newest record. Equipment, test program and probe card default to `default`.

Stream a TXT upload to temporary storage in bounded chunks. Allow files through 100 MiB. Hash the original bytes with SHA-256 during transfer. Reject identical content for the same wafer with an actionable duplicate message. Atomically publish the file and commit its record before reporting success. A failed import must leave the wafer status unchanged. Store raw files under server-generated names and retain the original filename for export.

## Parser extension

An external adapter obtains a record and downloads its original TXT through the local HTTP API. After parsing it posts structured test groups and optional trace links to that record. The core does not interpret ATE syntax. An optional external Python command can be invoked after import with the record ID and service URL. Parsing runs separately from archival. Without a configured adapter the record stays pending. Adapter errors are visible and retryable. Replace parser results transactionally on resubmission. Preserve hand-entered trace links.

Each group contains a name and measurement rows. Each row may provide die ID, X, Y, test item, value, unit, result and additional named fields. Compute counts from rows and show the original fields in drill-down. Sample measurements in the built-in demonstration are explicitly identified as demo data.

## Provenance and export

Represent an entity by its test record, kind and local identifier. A KGP package references a KGS stack, and a stack references individual KGD dies. An upstream record identifies its stage, lot and wafer even when identifiers recur across lots or retests. Store directed links between specific entities. Traverse through the same stack ID and record, including only reachable dies. Support intermediate stages through additional entities. Reject cross-project links and cycles. Users can maintain links from a record or publish them via the parser contract. Show downstream usages as well as sources.

Export the selected package and its reachable source records in one ZIP. For a whole-record export use all its source entities. Deduplicate files by record ID. A trace link must resolve to a specific retest before it can be saved. Include a JSON manifest with entity-level mappings, identity, original filenames, checksums and archive paths. Sanitize archive components and keep records with colliding filenames distinct.

## Implementation sequence and acceptance

1. Implement durable storage, schedule validation and a loopback HTTP server.
2. Implement raw import, parser integration, entity traversal and ZIP export.
3. Build the project tree, stage schedule, editable milestones and batch wafer form.
4. Build wafer details, results drill-down, retest selection and mapping editor.
5. Provide a clearly identified sample project with linked records and working exports. Support an empty database for real deployment.
6. Exercise the public HTTP paths for new projects, stages, wafers, date edits, upload, duplicate rejection, parser publication, retests, scoped trace export and restart persistence. Verify syntax and exercise the browser UI where available.

## Operating the service

From the project directory on the Linux desktop, run `python3 server.py` and open `http://127.0.0.1:8765` in a local browser. Use `--empty` on first start to skip demonstration data. Press Ctrl+C to stop the service. Copy the entire data directory to back it up. Restore by starting the service with `--data-dir` pointing to that copy.
