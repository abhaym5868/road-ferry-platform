(async () => {
  const el = id => document.getElementById("rf-playback-" + id);
  const panel = el("map"), slider = el("slider"), label = el("time");
  const formatter = new Intl.DateTimeFormat("en-IN", {
    timeZone:"Asia/Kolkata", hour12:false, fractionalSecondDigits:3,
    day:"2-digit", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit", second:"2-digit"
  });
  const clock = t => formatter.format(t) + " IST";
  function duration(ms) {
    const seconds = Math.floor(ms/1000);
    return [Math.floor(seconds/3600), Math.floor(seconds/60)%60, seconds%60]
      .map(n=>String(n).padStart(2,"0")).join(":");
  }
  const istValue = t => new Date(t+19800000).toISOString().slice(0,23);
  try {
    const data = await RoadFerry.apiFetch("/api/v1/tracking/sessions/"+panel.dataset.sessionId+"/route/?samples=true");
    const samples = gpsSamples(data.points);
    if (!samples.length) {
      label.textContent = "No usable GPS samples";
      el("empty").classList.remove("d-none");
      return;
    }
    const first = samples[0], last = samples.at(-1);
    const stats = gpsSummary(samples);
    const km = samples.reduce((total,p)=>total+(p.gap ? 0 : p.segment_distance_m),0)/1000;
    const span = last.time-first.time;
    const started = Date.parse(data.session.started_at);
    const ended = Date.parse(data.session.ended_at);
    const initialGap = Math.max(0,first.time-started);
    const finalGap = Number.isFinite(ended) ? Math.max(0,ended-last.time) : 0;
    el("stats").textContent = [
      "Connected GPS distance "+km.toFixed(3)+" km",
      "GPS span " + duration(span), "Moving " + duration(stats.moving),
      "Stationary " + duration(stats.stationary), "Gaps " + duration(stats.missing),
      "Average " + (span>stats.missing ? (km*3600000/(span-stats.missing)).toFixed(1) : "—") + " km/h",
      "Peak " + (samples.some(p=>p.speed_mps!=null) ? (stats.peak*3.6).toFixed(1) : "—") + " km/h"
    ].join("  ·  ");
    const picker = el("at");
    picker.min = istValue(first.time);
    picker.max = istValue(last.time);
    picker.value = picker.min;
    picker.disabled = false;
    el("find").disabled = false;
    el("find").onclick = ()=>{
      if (!picker.value) return;
      const selectedTime = Date.parse(picker.value+"+05:30");
      const sample = samples[nearestFix(samples,selectedTime)];
      jump(sample);
      el("match").textContent = "Nearest reading · "+clock(sample.time)+" · "+
        (Math.abs(sample.time-selectedTime)/1000).toFixed(3)+" s away";
    };
    let marker, map, frame, index = 0;
    slider.max = span;
    slider.disabled = false;
    function pause() {
      cancelAnimationFrame(frame);
      frame = null;
      el("play").disabled = !span;
      el("pause").disabled = true;
    }
    function seek(time, animate=false) {
      el("match").textContent = "";
      slider.value = time-first.time;
      index = nearestFix(samples,time);
      const p = samples[index];
      const a = samples[index - Number(time < p.time)], b = samples[index + Number(time > p.time)];
      const gap = a !== b && b.gap;
      let xy = [p.lng,p.lat];
      if (animate && !gap && a !== b) {
        const fraction = (time-a.time)/(b.time-a.time);
        xy = a.xy.map((n,i)=>n+(b.xy[i]-n)*fraction);
      }
      marker?.setLngLat(xy);
      label.textContent = (gap ? "GPS gap · " : "") + "Reading " + clock(p.time);
      el("meta").textContent = [clock(time), p.lat+", "+p.lng, "±"+p.accuracy_m+" m",
        p.speed_mps == null ? "Speed unavailable" : (p.speed_mps*3.6).toFixed(1)+" km/h",
        p.heading_deg == null ? "" : "Heading "+p.heading_deg+"°",
        p.still ? "Stationary sample" : "Recorded GPS",
        animate && a!==b && !gap ? "Interpolated marker" : ""].filter(Boolean).join(" · ");
      el("prev").disabled = index===0;
      el("next").disabled = index===samples.length-1;
    }
    function jump(p) {
      pause();
      seek(p.time);
      map?.easeTo({center:[p.lng,p.lat],duration:300});
    }
    function eventButton(text,p) {
      const button = document.createElement("button");
      button.className = "btn btn-light btn-sm text-start";
      button.textContent = text;
      button.onclick = ()=>jump(p);
      el("events").append(button);
    }
    if (initialGap>60000) eventButton("No initial GPS · "+duration(initialGap),first);
    if (finalGap>60000) eventButton("No final GPS · "+duration(finalGap),last);
    for (const [i,p] of samples.entries()) {
      if (p.gap) eventButton("Missing · "+clock(samples[i-1].time)+" → "+clock(p.time),p);
    }
    for (const stop of stats.stops) {
      eventButton("Stop · "+clock(stop.start.time)+" → "+(stop.departure ? clock(stop.departure.time) : "Last seen "+clock(stop.last.time)+" · departure unknown"),stop.start);
    }
    slider.oninput = ()=>{
      pause();
      seek(first.time+Number(slider.value));
      const p = samples[index];
      if (map && !map.getBounds().contains([p.lng,p.lat])) map.jumpTo({center:[p.lng,p.lat]});
    };
    el("prev").onclick = ()=>jump(samples[index-1]);
    el("next").onclick = ()=>jump(samples[index+1]);
    el("pause").onclick = pause;
    el("play").onclick = ()=>{
      let previous = performance.now();
      let time = slider.value===slider.max ? first.time : first.time+Number(slider.value);
      el("play").disabled = true;
      el("pause").disabled = false;
      function tick(now) {
        time = Math.min(last.time,time+(now-previous)*Number(el("rate").value));
        previous = now;
        seek(time,true);
        if (time<last.time) frame=requestAnimationFrame(tick);
        else pause();
      }
      frame=requestAnimationFrame(tick);
    };
    pause();
    seek(first.time);
    map = new maplibregl.Map({container:panel, style:"https://tiles.openfreemap.org/styles/liberty",center:first.xy,zoom:15});
    map.addControl(new maplibregl.NavigationControl());
    map.addControl(new maplibregl.FullscreenControl());
    const theme = el("theme");
    theme.disabled = false;
    theme.onclick = ()=>{
      const dark = theme.getAttribute("aria-pressed")!=="true";
      theme.setAttribute("aria-pressed",String(dark));
      theme.textContent = dark ? "Day map" : "Night map";
      map.setStyle("https://tiles.openfreemap.org/styles/"+(dark?"dark":"liberty"),{diff:false});
    };
    const bounds = new maplibregl.LngLatBounds();
    const features = [];
    for (const [i,p] of samples.entries()) {
      bounds.extend([p.lng,p.lat]);
      if (i && !p.gap && !p.still) features.push({type:"Feature",properties:{},
        geometry:{type:"LineString",coordinates:[samples[i-1].xy,p.xy]}});
      features.push({type:"Feature",properties:{i},geometry:{type:"Point",coordinates:[p.lng,p.lat]}});
    }
    map.fitBounds(bounds,{padding:55,maxZoom:16,duration:0});
    for (const [p,text,color] of [[first,"Start","#098661"],[last,"End","#d44920"]]) {
      new maplibregl.Marker({color}).setLngLat(p.xy).setPopup(new maplibregl.Popup().setText(text+" · "+clock(p.time))).addTo(map);
    }
    marker = new maplibregl.Marker({color:"#1265df",scale:0.75}).setLngLat(first.xy).addTo(map);
    map.on("click","fixes",e=>jump(samples[e.features[0].properties.i]));
    map.on("style.load",()=>{
      map.addSource("gps",{type:"geojson",data:{type:"FeatureCollection",features}});
      map.addLayer({id:"route",source:"gps",type:"line",paint:{"line-width":5,"line-color":"#1265df"}});
      map.addLayer({id:"fixes",source:"gps",type:"circle",filter:["==","$type","Point"],
        paint:{"circle-radius":5,"circle-color":"#fff","circle-stroke-width":2,"circle-stroke-color":"#106392"}});

    });
  } catch (error) {
    if (slider.disabled) label.textContent = "Unable to load GPS history";
    else panel.textContent = "Map unavailable · use the timeline below";
  }
})();
