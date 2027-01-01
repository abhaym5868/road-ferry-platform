/* Shortest path on the roads in the currently loaded vector tiles.
 * No network requests. A preview cannot establish every legal turn or access rule.
 */
function roadPreview(features, start, end) {
  const roads = new Set(["motorway","trunk","primary","secondary","tertiary","minor",
    "residential","unclassified","service","living_street"]);
  const scale = 111195 * Math.cos(start[1] * Math.PI / 180);
  const distance = (a,b)=>Math.hypot((a[0]-b[0])*scale,(a[1]-b[1])*111195);
  const nodes = new Map();
  const source = {xy:start, distance:Infinity};
  const target = {xy:end, distance:Infinity};

  function vertex(xy) {
    // Match shared tile vertices without joining nearby parallel roads.
    const key = xy[0].toFixed(6)+","+xy[1].toFixed(6);
    if (!nodes.has(key)) nodes.set(key,{xy,edges:new Map(),cost:Infinity});
    return nodes.get(key);
  }
  const edges = [];
  function snap(pin,edge) {
    const {a,b,dx,dy,length} = edge;
    const t = Math.max(0,Math.min(1,(
      (pin.xy[0]-a.xy[0])*scale*dx + (pin.xy[1]-a.xy[1])*111195*dy
    )/(length*length)));
    const xy = [a.xy[0]+t*(b.xy[0]-a.xy[0]),a.xy[1]+t*(b.xy[1]-a.xy[1])];
    const d = distance(pin.xy,xy);
    if (d < pin.distance) Object.assign(pin,{distance:d,xyOnRoad:xy,edge,t});
  }

  // Vector tiles can simplify away junction vertices. Split intersecting streets
  // on the same level only. Never infer a connection across a bridge or tunnel.
  function junction(e,f) {
    if (e.level!==f.level || e.a===f.a || e.b===f.b || e.a===f.b || e.b===f.a) return;
    const cross=e.dx*f.dy-e.dy*f.dx;
    if (Math.abs(cross)<0.001) return;
    const x=(f.a.xy[0]-e.a.xy[0])*scale;
    const y=(f.a.xy[1]-e.a.xy[1])*111195;
    const t=(x*f.dy-y*f.dx)/cross, u=(x*e.dy-y*e.dx)/cross;
    if (t<0 || t>1 || u<0 || u>1) return;
    const v=vertex([e.a.xy[0]+t*e.dx/scale,e.a.xy[1]+t*e.dy/111195]);
    e.cuts.set(v,t);
    f.cuts.set(v,u);
  }
  const buckets=new Map();
  function index(edge) {
    const [x,y]=edge.a.xy, [xx,yy]=edge.b.xy;
    // Limit intersection checks to segments sharing a ~100 m cell.
    const checked=new Set();
    for(let i=Math.floor(Math.min(x,xx)*1000);i<=Math.floor(Math.max(x,xx)*1000);i++){
      for(let j=Math.floor(Math.min(y,yy)*1000);j<=Math.floor(Math.max(y,yy)*1000);j++){
        const key=i+","+j;
        if(!buckets.has(key)) buckets.set(key,[]);
        const cell=buckets.get(key);
        for(const other of cell) {
          if (!checked.has(other)) junction(edge,other);
          checked.add(other);
        }
        cell.push(edge);
      }
    }
  }
  for (const feature of features) {
    const {properties:p,geometry:g} = feature;
    if (!roads.has(p.class) || ["no","private"].includes(p.access) || p.construction) continue;
    const lines = g.type==="LineString" ? [g.coordinates] : g.type==="MultiLineString" ? g.coordinates : [];
    const forward = Number(p.oneway)!==-1;
    const backward = !["1","yes","true"].includes(String(p.oneway));
    for (const line of lines) {
      let a;
      for (const xy of line) {
        const b = vertex(xy);
        if (a && a!==b) {
          const length = distance(a.xy,b.xy);
          const edge = {
            a,b,forward,backward,length,
            level:[p.layer||0,p.brunnel||""].join("/"),
            dx:(b.xy[0]-a.xy[0])*scale,dy:(b.xy[1]-a.xy[1])*111195,
            cuts:new Map([[a,0],[b,1]])
          };
          edges.push(edge);
          snap(source,edge);
          snap(target,edge);
        }
        a=b;
      }
    }
  }
  if (source.distance>100 || target.distance>100) return null;
  const origin=vertex(source.xyOnRoad), goal=vertex(target.xyOnRoad);
  for (const pin of [source,target]) pin.edge.cuts.set(vertex(pin.xyOnRoad),pin.t);
  // Very coarse tiles omit local streets. Bound the work of an interactive preview.
  if (edges.length>40000) return null;
  for (const edge of edges) index(edge);
  for (const edge of edges) {
    const cuts=[...edge.cuts].sort((a,b)=>a[1]-b[1]);
    for (let i=1;i<cuts.length;i++) {
      const a=cuts[i-1][0], b=cuts[i][0];
      const length=distance(a.xy,b.xy);
      if (edge.forward) a.edges.set(b,length);
      if (edge.backward) b.edges.set(a,length);
    }
  }

  // A* with straight-line distance as the lower bound on remaining length.
  const queue = [];
  function push(node,cost,parent) {
    node.cost=cost;
    node.parent=parent;
    const item={node,cost,priority:cost+distance(node.xy,goal.xy)};
    let i=queue.length;
    while (i>0) {
      const parentIndex=Math.floor((i-1)/2);
      if (queue[parentIndex].priority<=item.priority) break;
      queue[i]=queue[parentIndex];
      i=parentIndex;
    }
    queue[i]=item;
  }
  function pop() {
    const first=queue[0], last=queue.pop();
    if (queue.length) {
      let i=0;
      while (2*i+1<queue.length) {
        let child=2*i+1;
        if (queue[child+1]?.priority<queue[child].priority) child++;
        if (last.priority<=queue[child].priority) break;
        queue[i]=queue[child];
        i=child;
      }
      queue[i]=last;
    }
    return first;
  }
  push(origin,0,null);
  while (queue.length) {
    const {node,cost}=pop();
    if (cost!==node.cost) continue;
    if (node===goal) {
      const path=[];
      for (let v=goal;v;v=v.parent) path.push(v.xy);
      if (path.length<2) return null;
      return {path:path.reverse(),meters:Math.round(cost)};
    }
    for (const [next,length] of node.edges) {
      if (cost+length<next.cost) push(next,cost+length,node);
    }
  }
  return null;
}
