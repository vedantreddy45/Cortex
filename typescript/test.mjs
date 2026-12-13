import test from "node:test";
import assert from "node:assert/strict";
import {Cortex, CortexError} from "./cortex.ts";

test("reject malformed origins, credentials, profiles and mutation targets", () => {
  for (const url of ["http://example.org","https://user@host","https://host/path","file:///tmp/x"])
    assert.throws(()=>new Cortex(url,"lab"));
  assert.throws(()=>new Cortex("http://localhost","../other"));
  assert.throws(()=>new Cortex("http://localhost","lab",{apiKey:"bad"}));
  const client = new Cortex("http://localhost","lab");
  assert.throws(()=>client.update({id:"../other",version:1},"x"));
  assert.throws(()=>client.forget({id:"a".repeat(32),version:undefined}));
});

test("version conflicts surface without retries or copying response data", async t => {
  const mock = t.mock.method(globalThis,"fetch", async (url,init)=>{
    assert.equal(url,"http://localhost/v1/lab/memories/"+"a".repeat(32));
    assert.equal(init.redirect,"error");
    assert.equal(init.method,"PATCH");
    assert.equal(JSON.parse(init.body).expected_version,2);
    return new Response("sensitive text",{status:409});
  });
  await assert.rejects(new Cortex("http://localhost","lab").update({id:"a".repeat(32),version:2},"new"),
    e=>e instanceof CortexError && e.status===409 && !e.message.includes("sensitive"));
  assert.equal(mock.mock.callCount(),1);
});
