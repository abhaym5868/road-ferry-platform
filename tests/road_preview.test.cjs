const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const vm=require("node:vm");
const path=require("node:path");
const context={};
vm.runInNewContext(readFileSync(path.join(__dirname,"../static/js/road_preview.js"),"utf8"),context);

function street(coordinates,properties={}) {
  return {properties:{class:"minor",...properties},geometry:{type:"LineString",coordinates}};
}
const route=context.roadPreview;
const start=[72.830,21.170], finish=[72.835,21.175];

test("takes the shorter connected road with a turn and bypasses private shortcuts",()=>{
  const corner=[finish[0],start[1]];
  const result=route([
    street([start,corner,finish]),
    street([start,[72.826,21.175],finish]),
    street([start,finish],{access:"private"})
  ],start,finish);
  assert.equal(result.path.length,3);
  assert.deepEqual([...result.path[1]],corner);
  assert.ok(result.meters>1000 && result.meters<1100);
});

test("retains one way restrictions between two projections on a single road",()=>{
  const roads=[street([start,finish],{oneway:1})];
  const a=[72.831,21.171], b=[72.834,21.174];
  assert.ok(route(roads,a,b).meters>400);
  assert.equal(route(roads,b,a),null);
});

test("splits at a junction but never switches to a bridge, rail or disconnected spur",()=>{
  const east=street([start,[72.838,21.17]]);
  const north=[[72.835,21.168],finish];
  assert.equal(route([east,street(north)],start,finish).path.length,3);
  for(const props of [{brunnel:"bridge"},{class:"rail"},{layer:1}]) {
    assert.equal(route([east,street(north,props)],start,finish),null);
  }
  assert.equal(route([east],start,finish),null);
  assert.equal(route([],start,finish),null);
});
