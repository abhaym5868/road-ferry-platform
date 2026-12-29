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
      style: "https://tiles.openfreemap.org/styles/positron",
      attributionControl: false, scrollZoom: !target.closest(".compact")
    });
    map.addControl(new maplibregl.AttributionControl({ compact: true }));
    map.addControl(new maplibregl.NavigationControl({showCompass:false}), "top-right");
    map.on("error", () => {
      if (fallback || !map) return;
      if (map.getStyle()?.layers?.length && map.areTilesLoaded()) return;
      fallback = true;
      map.setStyle({version:8, sources:{streets:{type:"raster",tileSize:256,maxzoom:19,
        attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        tiles:["https://tile.openstreetmap.org/{z}/{x}/{y}.png"]}},
        layers:[{id:"roads",type:"raster",source:"streets",paint:{"raster-saturation":-0.6}}]});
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
  function icon(type="") {
    if(/bike|cycle|scooter/i.test(type))return "bicycle";
    if(/three|3.wheel|auto|rickshaw/i.test(type))return "taxi-front-fill";
    if(/bolero|pickup/i.test(type))return "truck";
    return "truck-front-fill";
  }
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
  if(personal) {
    let marker;
    window.addEventListener("rf:accepted",({detail:p})=>{
      if(!map)return;
      const point=[p.longitude,p.latitude];
      if(!marker){
        marker=new maplibregl.Marker({color:"#f25832"}).setLngLat(point).addTo(map);
        map.jumpTo({center:point,zoom:15});
      } else { move(marker,point); map.easeTo({center:point,duration:duration()}); }
      hint("Last accepted point · ±"+Math.round(p.accuracy_m)+" m");
    });
    return;
  }
  const markers=new Map(), list=el("fleet-list"), query=el("rider-query");
  const tabs=[...document.querySelectorAll(".fleet-tabs button")];
  let riders=[], shown=[], selected=null, mode="all", initial=true, busy=false, failed=false;
  const hasFix=r=>Number.isFinite(r.latitude)&&Number.isFinite(r.longitude);
  const live=r=>hasFix(r)&&!r.is_stale;
  const point=r=>[r.longitude,r.latitude];
  function fit(){
    const located=shown.filter(hasFix);
    if(!map||!located.length)return;
    const box=new maplibregl.LngLatBounds();
    located.forEach(r=>box.extend(point(r)));
    map.fitBounds(box,{maxZoom:14,padding:66,duration:initial?0:duration()});
    initial=false;
  }
  function focus(id){
    const r=shown.find(item=>item.session_id===id);
    if(!r||!hasFix(r)||!map)return;
    selected=id;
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
    const needle=query.value.trim().toLowerCase();
    const matches=riders.filter(r=>[r.rider_name,r.vehicle_type,r.vehicle_number,r.employee_code].join(" ").toLowerCase().includes(needle));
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
      const id=r.session_id, current=live(r), label=r.vehicle_type||"Vehicle unlisted";
      const status=!hasFix(r)?"Waiting for GPS":current?"Live":"Last known";
      const meta=[label,r.vehicle_number].filter(Boolean).join(" · ");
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
      button.firstChild.className="vehicle-icon bi bi-"+icon(label);
      button.querySelector("strong").textContent=r.rider_name;
      button.querySelector("small").textContent=meta;
      button.querySelector(".fix-details").textContent=r.last_recorded_at?
        new Date(r.last_recorded_at).toLocaleTimeString()+" · "+r.total_distance_km+" km logged":"";
      button.lastChild.className="status-pill "+(current?"fresh":"late");
      button.lastChild.textContent=status;
      if(!map||!hasFix(r))continue;
      let marker=markers.get(id);
      if(!marker){
        const pin=make("button","fleet-pin");
        pin.type="button";
        pin.onclick=()=>focus(id);
        pin.append(make("i",""));
        marker=new maplibregl.Marker({element:pin}).setLngLat(point(r)).addTo(map);
        markers.set(id,marker);
      }
      const pin=marker.getElement();
      pin.classList.toggle("delayed",!current);
      pin.firstChild.className="bi bi-"+icon(label);
      pin.title=button.title;
      pin.setAttribute("aria-label",button.title);
      move(marker,point(r));
      if(id===selected && current && !map.isMoving() && map.getCenter().distanceTo(point(r))>1)map.easeTo({center:point(r),duration:duration()});
    }
    for(const row of [...list.children])if(!keys.has(row.dataset.session))row.remove();
    if(!shown.length)list.append(make("p","directory-empty",failed?"Refresh to reconnect.":riders.length?"No matching riders.":"No open rider sessions."));
    el("fit-fleet").disabled=!visible.size||!map;
    hint(failed?"Fleet feed unavailable":!visible.size?(shown.length?"Waiting for GPS":"No locations to display"):"");
    if(initial||reframe)fit();
    highlight();
  }
  async function refresh(){
    if(busy)return;
    busy=true;
    const button=el("refresh-fleet"), controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),10000);
    button.disabled=true;
    try{
      const data=await window.RoadFerry.apiFetch("/api/v1/tracking/live/",{signal:controller.signal,cache:"no-store"});
      if(!Array.isArray(data?.riders))throw Error("No fleet");
      riders=data.riders;
      failed=false;
      el("map-time").textContent="Updated "+new Date().toLocaleTimeString("en-IN",{hour:"2-digit",minute:"2-digit",second:"2-digit"});
    }catch{
      failed=true;riders=[];initial=true;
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
  el("fit-fleet").onclick=()=>{selected=null;fit();highlight();};
  el("refresh-fleet").onclick=refresh;
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh();});
  setInterval(()=>{if(!document.hidden)refresh();},8000);
  refresh();
})();
