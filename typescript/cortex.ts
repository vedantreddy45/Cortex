// Node 24+ client. Keep developer keys on the server, outside browser bundles.
export type Mode = "keyword" | "semantic" | "hybrid" | "fusion" | "advanced";
export type Note = {id:string; version:number; text:string; created:string; topic:string; source:string};
export type Match = Note & {score:number; semantic:number; keyword:number; shared:string[]};
export type Observation = {dry_run:boolean; replayed:boolean; decisions:Array<{
  action:"add"|"update"|"review"|"skip"; reason:string; text:string; kind:string;
  turn:number; id?:string; version?:number;
}>};
export type Journey = {text:string; tokens:number; omitted:number; events:Array<{
  status:"current"|"previous"|"completed"; kind:"study"|"project"|"goal";
  included:boolean; quote:string;
  sources:Array<Pick<Note,"id"|"version"|"created"|"text"> & {confirmed_by_version?:number}>;
}>};

export class CortexError extends Error {
  status: number;
  constructor(status:number) {
    super("Cortex returned HTTP " + status);
    this.status = status;
  }
}

export class Cortex {
  #base: string;
  #headers: Record<string,string>;
  constructor(origin:string, profile:string, credentials:{apiKey?:string; localKey?:string} = {}) {
    const url = new URL(origin);
    const local = ["localhost","127.0.0.1","[::1]"].includes(url.hostname);
    if (url.href !== url.origin + "/" ||
        !(url.protocol === "https:" || (local && url.protocol === "http:")) ||
        !/^[a-zA-Z0-9_-]{1,48}$/.test(profile)) throw Error("Invalid origin or profile");
    const {apiKey,localKey} = credentials;
    if (apiKey !== undefined && (localKey !== undefined || !/^ctx_[a-zA-Z0-9_-]{43}$/.test(apiKey)))
      throw Error("Supply one valid credential");
    if (!local && !apiKey && !localKey) throw Error("Credentials required");
    this.#base = url.origin + "/v1/" + profile + "/";
    this.#headers = apiKey ? {Authorization:"Bearer " + apiKey} : {"X-Cortex-Key":localKey ?? "local"};
  }

  async #request<T>(path:string, body?:unknown, method="POST"):Promise<T> {
    // Never forward a credential on redirect or retry an uncertain write.
    const result = await fetch(this.#base + path, {
      method, redirect:"error", signal:AbortSignal.timeout(30000),
      headers:{...this.#headers,"Content-Type":"application/json"},
      body:JSON.stringify(body),
    });
    if (!result.ok) throw new CortexError(result.status);
    return await result.json() as T;
  }

  remember(text:string) { return this.#request<Note>("memories",{text}); }
  observe(text:string, eventId?:string) {
    return this.#request<Observation>("observe",{messages:[{role:"user",content:text}],event_id:eventId});
  }
  inspect(text:string) {
    return this.#request<Observation>("inspect",{messages:[{role:"user",content:text}]});
  }
  recall(query:string, options:{mode?:Mode; minimum?:number; limit?:number; as_of?:string}={}) {
    return this.#request<Match[]>("search",{...options,query});
  }
  synthesis() {
    return this.#request<{text:string; groups:Array<{quote:string;sources:Note[];disputed:boolean}>; unresolved:Note[]; unscanned:number}>("synthesis",undefined,"GET");
  }
  consolidate(offset=0,limit=12) {
    if (!Number.isSafeInteger(offset) || offset<0 || !Number.isInteger(limit) || limit<1 || limit>24) throw Error("Invalid review page");
    return this.#request<{total:number; offset:number; pairs:Array<{left:Note;right:Note;kind:"duplicate"|"conflict";disagreement:number;recommendation:string}>}>(`consolidate?offset=${offset}&limit=${limit}`);
  }
  resolve(keep:Pick<Note,"id"|"version">, hide:Pick<Note,"id"|"version">) {
    this.#target(keep);
    this.#target(hide);
    return this.#request<{token:string; kept:Note; hidden:Note; kind:string}>("resolutions",{
      keep:{id:keep.id,version:keep.version},hide:{id:hide.id,version:hide.version}
    });
  }
  resolutions() {
    return this.#request<Array<{token:string;decision:string;kept:string;hidden:string}>>("resolutions",undefined,"GET");
  }
  undoResolution(token:string) {
    if (!/^[a-f0-9]{32}$/.test(token)) throw Error("Invalid resolution token");
    return this.#request<{restored:boolean}>("resolutions/"+token,undefined,"DELETE");
  }
  journey(budget=128, as_of?:string) {
    return this.#request<Journey>("journey",{budget,as_of});
  }
  context(query:string, budget=128, mode:Mode="hybrid") {
    return this.#request<{text:string; tokens:number; ids:string[]}>("context",{query,budget,mode});
  }
  #target(note:Pick<Note,"id"|"version">) {
    if (!/^[a-f0-9]{32}$/.test(note.id) || !Number.isSafeInteger(note.version) || note.version < 1)
      throw Error("A memory ID and positive version are required");
    return "memories/" + note.id;
  }
  update(note:Pick<Note,"id"|"version">, text:string) {
    return this.#request<Note>(this.#target(note),{text,expected_version:note.version},"PATCH");
  }
  forget(note:Pick<Note,"id"|"version">) {
    return this.#request<{versions_deleted:number}>(this.#target(note)+"?expected_version="+note.version,undefined,"DELETE");
  }
}
