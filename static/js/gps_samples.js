/* Stationary observations confirm presence but never contribute extra geometry. */
function gpsSamples(points, samples = []) {
  let anchor = samples.at(-1)?.xy;
  for (const p of points) {
    const time = Date.parse(p.recorded_at);
    if (samples.length && time <= samples.at(-1).time) continue;
    if (p.is_accepted) anchor = [p.lng, p.lat];
    if (!anchor) continue;
    const previous = samples.at(-1);
    const gap = previous && time - previous.time > 60000;
    samples.push({...p, time, gap, xy:anchor, still:!p.is_accepted});
  }
  return samples;
}

function gpsSummary(samples) {
  let moving = 0, stationary = 0, missing = 0, peak = 0;
  const stops = [];
  let stop;
  samples.forEach((p,i) => {
    if (p.speed_mps != null) peak = Math.max(peak, p.speed_mps);
    if (!i) return;
    const prev = samples[i-1];
    const elapsed = p.time - prev.time;
    if (p.gap) missing += elapsed;
    else if (p.still) {
      stationary += elapsed;
      if (!stop) {
        stop = {start:prev, last:p};
        stops.push(stop);
      }
      stop.last = p;
    } else moving += elapsed;
    if (p.gap || !p.still) {
      if (stop && !p.gap) stop.departure = p;
      stop = null;
    }
  });
  return {moving, stationary, missing, peak, stops};
}

function nearestFix(samples, time) {
  let lo = 0, hi = samples.length - 1;
  while (lo < hi) {
    const mid = Math.floor((lo + hi)/2);
    if (samples[mid].time < time) lo = mid + 1;
    else hi = mid;
  }
  return lo && time - samples[lo-1].time <= samples[lo].time - time ? lo-1 : lo;
}
