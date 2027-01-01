const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

function script(name) {
  return fs.readFileSync(path.join(__dirname,"../static/js/",name+".js"),"utf8");
}

test("nearest recorded timestamp, stop, return leg and missing interval",()=>{
  const gps = {};
  vm.runInNewContext(script("gps_samples"),gps);
  const route = [[0,0,0],[3,1,0],[6,1,1],[21,1,1],[24,1,0],[27,0,0],[100,2,0]];
  const points = route.map(([t,x,y])=>({
    recorded_at:new Date(t*1000).toISOString(),lng:72+x*.0001,lat:19+y*.0001,
    is_accepted:t!==21,speed_mps:t===21?0:4
  }));
  const samples = gps.gpsSamples(points.slice(0,4));
  gps.gpsSamples(points.slice(4),samples);
  assert.equal(gps.nearestFix(samples,23500),4);
  assert.equal(gps.nearestFix(samples,40000),5);
  assert.equal(samples[6].gap,true);
  const result = gps.gpsSummary(samples);
  assert.equal(result.stops[0].departure.time,24000);
  assert.equal(result.missing,73000);
  assert.equal(result.stationary,15000);
  assert.equal(result.moving,12000);
});

test("offline samples stay ordered through a failed upload and concurrent new reading",async()=>{
  const listeners = {}, queue = new Map(), sent = [];
  let position, id = 0, fail = true, cleared = false;
  const context = {
    window:{addEventListener:(name,fn)=>listeners[name]=fn,dispatchEvent:()=>{},
      RoadFerry:{generatePingId:()=>String(++id),apiFetch:async(url,options)=>{
        const ping = JSON.parse(options.body);
        sent.push(ping.client_ping_id);
        if (fail) throw Error("connection lost");
        if (sent.length===2) fix(9);
        return {stored:true,accepted:true,session_id:7};
      }}},
    document:{getElementById:key=>key==="rf-tracker-root"?{dataset:{sessionId:"7"}}:null,
      querySelectorAll:()=>[],addEventListener:(name,fn)=>listeners[name]=fn},
    navigator:{onLine:false,geolocation:{watchPosition:fn=>{position=fn;return 1;},clearWatch:()=>{cleared=true;}}},
    sessionStorage:{getItem:key=>queue.get(key),setItem:(key,value)=>queue.set(key,value),removeItem:key=>queue.delete(key)},
    setTimeout:(fn,ms)=>{if(ms===600)fn();},CustomEvent:class {}
  };
  vm.runInNewContext(script("rider_tracker"),context);
  listeners.DOMContentLoaded();
  const start = Date.now()-30000;
  function fix(seconds) {
    position({timestamp:start+1000*seconds,coords:{latitude:19+seconds*.0001,longitude:72,accuracy:6,speed:5,heading:0}});
  }
  fix(0);
  fix(1);
  fix(3);
  fix(6);
  assert.equal(sent.length,0);
  context.navigator.onLine=true;
  await listeners.online();
  assert.deepEqual(sent,["1"]);
  fail=false;
  await listeners.online();
  assert.deepEqual(sent,["1","1","2","3","4"]);
  assert.equal([...queue.values()][0],"[]");
  listeners.pagehide();
  assert.equal(cleared,true);
  fix(12);
  assert.equal(sent.length,5);
});

test("missing consent and denied device permission do not create a session",async()=>{
  let checked = false, prompts = 0, opened = 0;
  const ctx = {
    window:{isSecureContext:true,addEventListener:()=>{},
      RoadFerry:{showToast:()=>{},apiFetch:()=>{opened++;}}},
    document:{getElementById:id=>id==="rf-gps-consent"?{checked}:{}, addEventListener:()=>{}},
    navigator:{geolocation:{getCurrentPosition:(success,fail)=>{prompts++;fail({code:1});}}}
  };
  vm.runInNewContext(script("rider_tracker"),ctx);
  await ctx.window.RoadFerryTracker.goOnline();
  assert.equal(prompts,0);
  checked=true;
  await ctx.window.RoadFerryTracker.goOnline();
  assert.equal(prompts,1);
  assert.equal(opened,0);
});

test("explicit offline stops acquisition before the server responds",async()=>{
  const listeners = {}, storage = new Map();
  let position, cleared = false, resolveStop, fixCount = 0;
  const ctx = {
    window:{
      addEventListener:(key,fn)=>listeners[key]=fn, dispatchEvent:()=>{},
      location:{reload:()=>{}},
      RoadFerry:{
        generatePingId:()=>String(++fixCount), showToast:()=>{},
        apiFetch:url=>{
          assert.equal(url,"/api/v1/tracking/session/stop/");
          assert.ok(cleared);
          return new Promise(resolve=>{resolveStop=resolve;});
        }
      }
    },
    sessionStorage:{
      getItem:key=>storage.get(key), setItem:(key,value)=>storage.set(key,value),
      removeItem:key=>storage.delete(key)
    },
    document:{
      getElementById:key=>key==="rf-tracker-root"?{dataset:{sessionId:"9"}}:null,
      addEventListener:(key,fn)=>listeners[key]=fn,querySelectorAll:()=>[]
    },
    navigator:{onLine:false,geolocation:{
      watchPosition:fn=>{position=fn;return 0;},
      clearWatch:id=>{assert.equal(id,0);cleared=true;}
    }},
    CustomEvent:class {}
  };
  vm.runInNewContext(script("rider_tracker"),ctx);
  listeners.DOMContentLoaded();
  const closing = ctx.window.RoadFerryTracker.goOffline();
  assert.equal(cleared,true);
  position({timestamp:Date.now(),coords:{latitude:21,longitude:72,accuracy:4}});
  assert.equal(fixCount,0);
  resolveStop({active:false});
  await closing;
});
