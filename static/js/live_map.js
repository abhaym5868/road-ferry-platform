/* Same-origin Django data only. The external map host supplies basemap tiles. */
(() => {
  const el = id => document.getElementById(id);
  const personal = el("rf-personal-map");
  const target = personal || el("rf-live-map");
  if (!target) return;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const message = personal ? el("personal-label") : el("map-message");
  const duration = () => reduce.matches ? 0 : 600;
  let map, mapProblem = "", fallback = false;
  function hint(text) {
    message.textContent = mapProblem || text;
    message.hidden = !message.textContent;
  }
  function unavailable() {
    mapProblem = "Map unavailable. Check your connection and WebGL.";
    hint("");
  }
  try {
    map = new maplibregl.Map({
      container: target, center: [72.831, 21.17], zoom: 11, maxZoom: 18,
      style: "https://tiles.openfreemap.org/styles/liberty",
      attributionControl: false, scrollZoom: !target.closest(".compact")
    });
    map.addControl(new maplibregl.AttributionControl({ compact: true }));
    map.addControl(new maplibregl.NavigationControl({showCompass:true,visualizePitch:true}), "top-right");
    map.on("error", () => {
      if (fallback || !map) return;
      if (map.getStyle()?.layers?.length) return;
      fallback = true;
      map.setStyle({version:8, sources:{streets:{type:"raster",tileSize:256,maxzoom:19,
        attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        tiles:["https://tile.openstreetmap.org/{z}/{x}/{y}.png"]}},
        layers:[{id:"roads",type:"raster",source:"streets",paint:{"raster-saturation":0}}]});
    });
    new ResizeObserver(()=>map.resize()).observe(target);
    setTimeout(()=>{
      if (!map.getStyle()?.layers?.length) unavailable();
    },20000);
    map.on("idle",()=>{if(mapProblem){mapProblem=""; hint("");}});
  } catch { unavailable(); }
  const make=(tag,cls,text)=>{
    const node=document.createElement(tag);
    node.className=cls;
    if(text!==undefined)node.textContent=text;
    return node;
  };
  function move(marker,point) {
    const from=marker.getLngLat();
    if(from.lng===point[0] && from.lat===point[1]) return;
    cancelAnimationFrame(marker.frame);
    const start=performance.now();
    function step(time){
      const t=duration()?Math.min(1,Math.max(0,(time-start)/duration())):1;
      marker.setLngLat([from.lng+(point[0]-from.lng)*t,from.lat+(point[1]-from.lat)*t]);
      if(t<1)marker.frame=requestAnimationFrame(step);
    }
    step(start);
  }
  const flags = new Map();
  let points = [];
  let fleet = [], myFix = null, overview = false;
  const stage = target.parentElement;
  const tools = make("div","geo-tools");
  const card = make("div","geo-card");
  const copy = make("div","geo-copy");
  const title = make("strong",""), info = make("small","");
  const navigate = make("a","geo-nav","Navigate ↗");
  navigate.target="_blank";
  navigate.rel="noopener noreferrer";
  const estimate = make("small","road-estimate");
  copy.append(title,info,estimate);
  card.hidden=true;
  card.append(copy,navigate);
  let stopsNow=[], destination=null, selected=null, following=true, night=false;
  let showFlags = true;
  let flagControl;
  let routeKey = "", route = null;
  const trails=new Map();
  const hasFix=r=>Number.isFinite(r.latitude)&&Number.isFinite(r.longitude);
  const live=r=>hasFix(r)&&!r.is_stale;
  const point=r=>[r.longitude,r.latitude];
  function control(parent,label,icon,action){
    const button=make("button","geo-tool");
    button.type="button";
    button.title=label;
    button.setAttribute("aria-label",label);
    button.append(make("i","bi bi-"+icon));
    button.onclick=action;
    parent.append(button);
    return button;
  }
  function reset(){
    destination=selected=null;
    following=true;
    if(personal){
      if(myFix) map.easeTo({center:myFix,zoom:16,duration:duration()});
    }else{fit();highlight();}
    updateCard();
  }
  control(card,"Close selection","x-lg",reset);
  if(map){
    stage.append(tools,card);
    if(personal)control(tools,"Follow my location","crosshair",reset);
    else {
      tools.append(el("fit-fleet"));
      flagControl=control(tools,"Hide assigned flags","flag-fill",()=>setFlags(!showFlags));
      flagControl.append(make("span","","Hide flags"));
      flagControl.setAttribute("aria-pressed","true");
      flagControl.classList.add("flag-switch");
    }
    const dark=control(tools,"Night map","moon-stars-fill",()=>{
      night=!night;
      dark.setAttribute("aria-pressed",String(night));
      fallback=false;
      map.setStyle("https://tiles.openfreemap.org/styles/"+(night?"dark":"liberty"),{diff:false});
    });
    dark.setAttribute("aria-pressed","false");
    const tilt=control(tools,"Tilt map","layers-fill",()=>{
      const angled=map.getPitch()<20;
      map.easeTo({pitch:angled?48:0,bearing:angled?map.getBearing():0,duration:duration()});
    });
    map.on("pitchend",()=>tilt.setAttribute("aria-pressed",String(map.getPitch()>20)));
    map.on("dragstart",()=>{following=false;updateCard();});
    map.addControl(new maplibregl.FullscreenControl({container:stage}),"top-right");
    if(!personal){
      const resume=control(card,"Resume following","crosshair",()=>focus(selected));
      resume.id="resume-follow";
    }
    map.on("style.load",()=>map.once("idle",drawTrack));
  }
  const session = Number(el("rf-tracker-root")?.dataset.sessionId);
  let sharingEnded = false;
  let loadingTrail = null;
  async function refreshTrail(id) {
    if (!id || !map || loadingTrail===id || sharingEnded) return;
    loadingTrail = id;
    try {
      const samples = trails.get(personal ? "me" : id) || [];
      const cursor = samples.at(-1)?.id || 0;
      const data = await RoadFerry.apiFetch(
        "/api/v1/tracking/sessions/"+id+"/route/?samples=true&after_id="+cursor,
        {cache:"no-store"}
      );
      if (sharingEnded || id !== (personal ? session : selected)) return;
      if (!data.points.length && samples.length) return;
      gpsSamples(data.points, samples);
      trails.set(personal ? "me" : id,samples);
      if (personal && samples.length) {
        myFix = samples.at(-1).xy;
        if (marker) marker.setLngLat(myFix);
        if (!marker) {
          marker = new maplibregl.Marker({color:"#f25832"}).setLngLat(myFix).addTo(map);
          if (following) map.jumpTo({center:myFix,zoom:15});
        }
      }
      drawTrack();
    } catch {
      hint("Route unavailable · retrying");
    } finally {
      if (loadingTrail===id) loadingTrail = null;
    }
  }
  let marker;

  // Compute only the selected assignment. Map refreshes never upload a position
  // or history to a directions provider.
  function assignmentFix(stop) {
    if (!stop || stop.reached || !showFlags || stop.distance==null) return null;
    if (personal) return !sharingEnded ? myFix : null;
    const assigned = fleet.find(r=>r.rider_id===stop.rider);
    return assigned && live(assigned) ? point(assigned) : null;
  }
  function previewFor(stop) {
    estimate.hidden = !stop || stop.reached;
    const start = assignmentFix(stop);
    if (!start) {
      routeKey="";
      route=null;
      estimate.textContent="Waiting for the assigned employee’s live GPS";
      return null;
    }
    if (fallback) {
      estimate.textContent="Road preview needs vector tiles";
      return null;
    }
    if (map.isMoving() || !map.getSource("openmaptiles") || !map.isSourceLoaded("openmaptiles")) {
      estimate.textContent="Checking nearby roads…";
      map.off("idle",drawTrack);
      map.once("idle",drawTrack);
      return null;
    }
    const end = [stop.lng,stop.lat];
    const key = [stop.id,stop.rider,...start,...end,night].join("/");
    if (key!==routeKey) {
      const roads = map.querySourceFeatures("openmaptiles",{sourceLayer:"transportation"});
      route = roadPreview(roads,start,end);
      routeKey=key;
    }
    estimate.textContent = route
      ? "Road preview · "+(route.meters<1000 ? route.meters+" m" : (route.meters/1000).toFixed(2)+" km")
      : "No connected roads found in this view";
    estimate.title = "Shortest connected road path on the loaded map. Turn restrictions and closures may be incomplete.";
    return route;
  }
  function resolveRoads() {
    if (destination==null || !map) return;
    routeKey="";
    map.off("idle",drawTrack);
    if (map.isStyleLoaded() && !map.isMoving()) drawTrack();
    else map.once("idle",drawTrack);
  }
  map?.on("moveend",resolveRoads);
  map?.on("sourcedata",event=>{
    if (event.sourceId==="openmaptiles" && event.isSourceLoaded && !map.isMoving()) {
      resolveRoads();
    }
  });
  function drawTrack(){
    if(!map)return;
    const s=stopsNow.find(s=>s.id===destination);
    const r=fleet.find(r=>s?r.rider_id===s.rider:r.session_id===selected);

    const path=trails.get(personal?"me":r?.session_id);
    const data={type:"FeatureCollection",features:[]};
    function line(kind,coordinates){
      data.features.push({type:"Feature",properties:{kind},geometry:{type:"LineString",coordinates}});
    }
    let segment = [];
    for (const sample of path || []) {
      if (sample.gap) {
        if (segment.length>1) line("trail",segment);
        segment = [];
      }
      if (!sample.still) segment.push(sample.xy);
    }
    if (segment.length>1) line("trail",segment);
    const preview=previewFor(s);
    if (preview) line("road",preview.path);
    const src=map.getSource("movement");
    if(src){src.setData(data);return;}
    if(!map.isStyleLoaded()){map.once("idle",drawTrack);return;}
    map.addSource("movement",{type:"geojson",data});
    for(const [id,kind,color,width] of [["edge","trail","#fff",8],["track","trail","#1465ef",5],["road-edge","road","#fff",8],["guide","road","#eb531f",5]]){
      const paint={"line-color":color,"line-width":width};
      map.addLayer({id:"rf-"+id,type:"line",source:"movement",filter:["==",["get","kind"],kind],
        layout:{"line-cap":"round","line-join":"round"},paint});
    }
  }
  function updateCard(){
    const s=stopsNow.find(s=>s.id===destination);
    const r=fleet.find(r=>r.session_id===selected);
    card.hidden=!s&&!r;
    navigate.hidden=!s;
    if(map&&!personal)el("resume-follow").hidden=!r||following||!live(r);
    if(s){
      const employee=fleet.find(r=>r.rider_id===s.rider);
      title.textContent=(employee?.employee_code ? employee.employee_code+" · " : "")+s.title;
      info.textContent=(personal?"":s.employee+" · ")+s.status;
      navigate.href="https://www.google.com/maps/dir/?api=1&destination="+s.lat+","+s.lng+"&travelmode=driving&dir_action=navigate";
    }else if(r){
      title.textContent=r.rider_name;
      info.textContent=(!live(r)?"Last known":following?"Following":"Follow paused")+" · "+r.total_distance_km+" km · "+(r.speed_mps==null?"—":(r.speed_mps*3.6).toFixed(1))+" km/h · "+(r.last_recorded_at ? new Date(r.last_recorded_at).toLocaleTimeString("en-IN",{timeZone:"Asia/Kolkata"})+" IST" : "Waiting")+
        (r.accuracy_m==null?"":" · ±"+Math.round(r.accuracy_m)+" m");
    }
    drawTrack();
  }
  function drawZones() {
    if (!map) return;
    if (!map.getSource("arrival-zones") && !map.isStyleLoaded()) {map.once("idle",drawZones);return;}
    const data = {type:"FeatureCollection", features:points.map(s=>{
      const coords = [];
      for(let i=0;i<64;i++){
        const angle = i*Math.PI/32;
        const delta = 100/111195;
        coords.push([s.lng + delta*Math.cos(angle)/Math.max(.0001,Math.cos(s.lat*Math.PI/180)),
          s.lat + delta*Math.sin(angle)]);
      }
      coords.push(coords[0]);
      return {type:"Feature",geometry:{type:"Polygon",coordinates:[coords]},
        properties:{color:s.reached?"#008462":"#1955aa"}};
    })};
    const source = map.getSource("arrival-zones");
    if (source) { source.setData(data); return; }
    map.addSource("arrival-zones",{type:"geojson",data});
    map.addLayer({id:"zone-fill",type:"fill",source:"arrival-zones",
      paint:{"fill-color":["get","color"],"fill-opacity":.12}});
    map.addLayer({id:"zone-ring",type:"line",source:"arrival-zones", minzoom:12,
      paint:{"line-color":["get","color"],"line-dasharray":[3,3],"line-width":1.6}});
  }
  map?.on("style.load",()=>map.once("idle",drawZones));
  function setFlags(visible) {
    showFlags=visible;
    for (const layer of ["zone-fill","zone-ring"]) {
      if (map.getLayer(layer)) map.setLayoutProperty(layer,"visibility",visible?"visible":"none");
    }
    flagControl.setAttribute("aria-pressed",String(visible));
    flagControl.title=visible?"Hide assigned flags":"Show assigned flags";
    flagControl.setAttribute("aria-label",flagControl.title);
    flagControl.lastChild.textContent=visible?"Hide flags":"Show flags";
    if (!visible && destination!=null) {
      destination=selected=null;
      following=true;
      highlight();
    }
    renderFlags();
    el("fit-fleet").disabled=!flags.size && !shown.some(hasFix);
  }
  window.addEventListener("rf:stops", ({detail:stops}) => {
    if (!map) return;
    stopsNow=stops;
    renderFlags();
  });
  function renderFlags(){
    const stops=showFlags ? stopsNow : [];
    if(destination!=null && !stops.some(s=>s.id===destination)){
      destination=selected=null;
      if (!personal) highlight();
    }
    updateCard();
    if (JSON.stringify(points) !== JSON.stringify(stops.map(({lat,lng,reached})=>({lat,lng,reached})))) {
      points = stops.map(({lat,lng,reached})=>({lat,lng,reached}));
      drawZones();
    }
    for (const [id, marker] of flags) {
      if (!stops.some(s=>s.id===id)) {
        marker.remove();
        flags.delete(id);
      }
    }
    for (const s of stops) {
      let flag = flags.get(s.id);
      if (!flag) {
        const node = make("button","stop-flag");
        node.type="button";
        node.append(make("i","bi bi-flag-fill"));
        node.onclick=()=>{
          const stop=stopsNow.find(item=>item.id===s.id);
          if(stop)window.dispatchEvent(new CustomEvent("rf:locate",{detail:stop}));
        };
        flag = new maplibregl.Marker({element:node,anchor:"bottom"}).setLngLat([s.lng,s.lat]).addTo(map);
        flags.set(s.id,flag);
      }
      flag.setLngLat([s.lng,s.lat]);
      flag.getElement().title = s.title+" · "+s.employee+" · "+s.status;
      flag.getElement().setAttribute("aria-label",flag.getElement().title);
      flag.getElement().classList.toggle("reached",s.reached);
    }
    if (!personal && flags.size) el("fit-fleet").disabled=false;
    if (stops.length && !myFix && !fleet.length && !overview) {
      const box = new maplibregl.LngLatBounds();
      stops.forEach(s=>box.extend([s.lng,s.lat]));
      map.fitBounds(box,{maxZoom:14,padding:48,duration:0});
      overview = true;
    }
  }
  window.addEventListener("rf:locate",({detail:s})=>{
    if (!map) return unavailable();
    if (!showFlags && flagControl) setFlags(true);
    const r = fleet.find(r=>r.rider_id===s.rider);
    const fix = assignmentFix(s);
    destination=s.id;
    routeKey="";
    following=false;
    if (!personal) {
      selected=r?.session_id ?? null;
      if (selected) refreshTrail(selected);
      if(!shown.includes(r)&&r){query.value="";mode="all";render();}
      highlight();
    }
    updateCard();
    const box = new maplibregl.LngLatBounds().extend([s.lng,s.lat]);
    if (fix) box.extend(fix);
    const padding={top:78,bottom:112,left:42,right:54};
    map.fitBounds(box,{padding,maxZoom:16,duration:duration()});
    if (fix) map.once("idle",()=>{
      if (destination!==s.id || !route) return;
      const view=map.getBounds();
      if (route.path.some(xy=>!view.contains(xy))) {
        for (const xy of route.path) box.extend(xy);
        map.fitBounds(box,{padding,maxZoom:16,duration:duration()});
      }
    });
    target.scrollIntoView({block:"center",behavior:reduce.matches?"instant":"smooth"});
  });
  if(personal) {
    refreshTrail(session);
    const trailTimer = setInterval(()=>{ if (!document.hidden) refreshTrail(session); },15000);
    window.addEventListener("rf:sharing-ended",()=>{
      sharingEnded = true;
      clearInterval(trailTimer);
    });
    window.addEventListener("rf:accepted",({detail:p})=>{
      if(!map || sharingEnded)return;
      const point=[p.longitude,p.latitude];
      if (Date.now()-Date.parse(p.recorded_at)>60000) return;
      myFix=point;
      refreshTrail(session);
      updateCard();
      if(!marker){
        marker=new maplibregl.Marker({color:"#f25832"}).setLngLat(point).addTo(map);
        if(following)map.jumpTo({center:point,zoom:15});
      } else { move(marker,point); if(following)map.easeTo({center:point,duration:duration()}); }
      hint("Last accepted point · ±"+Math.round(p.accuracy_m)+" m");
    });
    return;
  }
  const markers=new Map(), list=el("fleet-list"), query=el("rider-query");
  const tabs=[...document.querySelectorAll(".fleet-tabs button")];
  let offlineNames=[];
  let riders=[], shown=[], mode="all", initial=true, busy=false, failed=false;
  function fit(){
    const located=shown.filter(hasFix);
    if(!map||(!located.length && !flags.size))return;
    const box=new maplibregl.LngLatBounds();
    located.forEach(r=>box.extend(point(r)));
    if (showFlags && !query.value && mode==="all") flags.forEach(m=>box.extend(m.getLngLat()));
    if(box.isEmpty())return;
    map.fitBounds(box,{maxZoom:14,padding:66,duration:initial?0:duration()});
    initial=false;
  }
  function focus(id){
    const r=shown.find(item=>item.session_id===id);
    if(!r||!hasFix(r)||!map)return;
    selected=id;
    refreshTrail(id);
    destination=null;
    following=true;
    updateCard();
    map.easeTo({center:point(r),zoom:Math.max(14,map.getZoom()),duration:duration()});
    highlight();
    const row=list.querySelector('[data-session="'+id+'"]');
    if(row)list.scrollTop=Math.max(0,row.offsetTop-list.offsetTop-6);
    if(matchMedia("(max-width:760px)").matches)target.scrollIntoView({block:"center",behavior:reduce.matches?"instant":"smooth"});
  }
  function highlight(){
    for(const [id,marker] of markers)marker.getElement().classList.toggle("chosen",id===selected);
    for(const row of list.children)row.classList.toggle("chosen",Number(row.dataset.session)===selected);
  }
  function render(reframe=false){
    if(reframe){destination=selected=null;}
    for(const id of trails.keys())if(!riders.some(r=>r.session_id===id))trails.delete(id);
    if (selected && !document.hidden) refreshTrail(selected);
    const needle=query.value.trim().toLowerCase();
    const offline = stage.closest(".fleet-panel").querySelector(".offline-list");
    const names = offlineNames.filter(name=>name.toLowerCase().includes(needle));
    offline.hidden = mode!=="all" || !names.length;
    offline.querySelector("span").textContent = names.length;
    offline.querySelector("ul").replaceChildren(...names.map(name=>make("li","py-1",name)));
    const matches=riders.filter(r=>[r.rider_name,r.employee_code].join(" ").toLowerCase().includes(needle));
    const filtered={all:matches,live:matches.filter(live),delayed:matches.filter(r=>!live(r))};
    tabs.forEach(tab=>{
      tab.setAttribute("aria-pressed", String(mode===tab.dataset.mode));
      tab.querySelector("span").textContent=filtered[tab.dataset.mode].length;
    });
    shown=filtered[mode];
    const visible=new Set(shown.filter(hasFix).map(r=>r.session_id));
    for(const [id,m] of markers){
      if(!visible.has(id)){cancelAnimationFrame(m.frame);m.remove();markers.delete(id);}
    }
    if(!visible.has(selected))selected=null;
    const keys=new Set();
    for(const r of shown){
      const id=r.session_id, current=live(r);
      const status=!hasFix(r)?"Waiting for GPS":current?(r.speed_mps!=null && r.speed_mps<0.6?"Stopped":"Live"):"Delayed";
      const meta=r.employee_code ? "Employee ID "+r.employee_code : "Field employee";
      keys.add(String(id));
      let row=list.querySelector('[data-session="'+id+'"]');
      if(!row){
        row=make("div","fleet-row");
        row.dataset.session=id;
        const button=make("button","rider-pick");
        button.type="button";
        button.onclick=()=>focus(id);
        const text=make("span","rider-copy");
        text.append(make("strong",""),make("small",""),make("small","fix-details"));
        button.append(make("i",""),text,make("span",""));
        const link=make("a","history-link");
        link.href=list.dataset.route.replace("12345",String(id));
        link.append(make("i","bi bi-chevron-right"));
        link.setAttribute("aria-label","Route history for "+r.rider_name);
        row.append(button,link);
        list.append(row);
      }
      const button=row.firstChild;
      button.disabled=!hasFix(r)||!map;
      button.title=[r.rider_name,meta,status,r.last_recorded_at?new Date(r.last_recorded_at).toLocaleTimeString():"",r.total_distance_km+" km"].join(" · ");
      button.firstChild.className="vehicle-icon bi bi-person-circle";
      button.querySelector("strong").textContent=r.rider_name;
      button.querySelector("small").textContent=meta;
      button.querySelector(".fix-details").textContent=r.last_recorded_at?
        r.total_distance_km+" km · "+(r.speed_mps==null?"—":(r.speed_mps*3.6).toFixed(1))+" km/h · "+(r.last_recorded_at ? new Date(r.last_recorded_at).toLocaleTimeString("en-IN",{timeZone:"Asia/Kolkata"})+" IST" : "Waiting"):"";
      button.lastChild.className="status-pill "+(current?"fresh":"late");
      button.lastChild.textContent=status;
      if(!map||!hasFix(r))continue;
      let marker=markers.get(id);
      if(!marker){
        const pin=make("button","fleet-pin");
        pin.type="button";
        pin.onclick=()=>focus(id);
        pin.append(make("i",""),make("span","employee-pin-id"));
        marker=new maplibregl.Marker({element:pin}).setLngLat(point(r)).addTo(map);
        markers.set(id,marker);
      }
      const pin=marker.getElement();
      pin.classList.toggle("delayed",!current);
      pin.firstChild.className=r.heading_deg==null?"bi bi-person-fill":"bi bi-cursor-fill";
      pin.firstChild.style.transform="rotate("+((r.heading_deg??45)-45-map.getBearing())+"deg)";
      const employeeId = r.employee_code || "ID "+r.rider_id;
      pin.lastChild.textContent=employeeId;
      pin.title=employeeId+" · "+button.title;
      pin.setAttribute("aria-label",pin.title);
      move(marker,point(r));
      if(following && id===selected && current && !map.isMoving() && map.getCenter().distanceTo(point(r))>1)map.easeTo({center:point(r),duration:duration()});
    }
    for(const row of [...list.children])if(!keys.has(row.dataset.session))row.remove();
    if(!shown.length && offline.hidden)list.append(make("p","directory-empty",failed?"Refresh to reconnect.":riders.length?"No matching employees.":"No employees are live."));
    el("fit-fleet").disabled=(!visible.size&&!flags.size)||!map;
    hint(failed?"Employee location feed unavailable":!visible.size?(shown.length?"Waiting for GPS":"No locations to display"):"");
    if((initial&&!destination)||reframe)fit();
    updateCard();
    highlight();
  }
  async function refresh(){
    if(busy)return;
    busy=true;
    const button=el("refresh-fleet"), controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),10000);
    button.disabled=true;
    try{
      const data=await window.RoadFerry.apiFetch("/api/v1/tracking/live/?directory=true",{signal:controller.signal,cache:"no-store"});
      if(!Array.isArray(data?.riders))throw Error("No fleet");
      offlineNames=data.offline || [];
      riders=fleet=data.riders;
      failed=false;
      el("map-time").textContent="Updated "+new Date().toLocaleTimeString("en-IN",{hour:"2-digit",minute:"2-digit",second:"2-digit"});
    }catch{
      offlineNames=[];
      failed=true;riders=fleet=[];initial=true;
      el("map-time").textContent="Retrying…";
    }finally{
      clearTimeout(timeout);busy=false;button.disabled=false;
    }
    const state=el("fleet-state");
    state.textContent=failed?"Disconnected":riders.filter(live).length+" live";
    state.classList.toggle("connected",!failed&&riders.some(live));
    if(el("rf-session-count"))el("rf-session-count").textContent=failed?"—":riders.length;
    render();
  }
  query.oninput=()=>render(true);
  tabs.forEach(tab=>tab.onclick=()=>{mode=tab.dataset.mode;render(true);});
  el("fit-fleet").onclick=reset;
  el("refresh-fleet").onclick=refresh;
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh();});
  setInterval(()=>{if(!document.hidden)refresh();},8000);
  refresh();
})();
