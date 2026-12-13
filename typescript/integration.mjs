// Run only against the temporary server created by the integration test.
import assert from "node:assert/strict";
import {Cortex} from "./cortex.ts";
const client = new Cortex("http://127.0.0.1:" + Number(process.argv[2]), "sdk_test");
assert.equal((await client.inspect("I study Python.")).dry_run,true);
assert.equal((await client.journey()).events.length,0);
const note = await client.remember("I study Python.");
await client.observe("I finished Python and started learning SQL.","event-one");
assert.equal((await client.journey()).events[0].status,"completed");
const [match] = await client.recall("SQL");
assert.equal(match.version,2);
assert.deepEqual((await client.context("SQL")).ids,[note.id]);
await assert.rejects(client.update(note,"I study Rust."),e=>e.status===409);
const next = await client.update(match,"I study Rust.");
assert.equal((await client.forget(next)).versions_deleted,3);
