// Keep detections and exported zones in the original frame's coordinates.
export function viewBox(box, mirrored) {
  if (!mirrored) return box
  const [l,t,r,b,...rest] = box
  return [1-r,t,1-l,b,...rest]
}

export function sourcePoint([x,y], mirrored) {
  return [mirrored ? 1-x : x,y]
}

export const detectors = {
  people:{title:'People', limit:.45, note:'Counts people in the zone. No role check.'},
  exam:{title:'Exam staff',limit:.10,note:'Up to two invigilator candidates. Review detections.'},
  teacher:{title:'Teacher',limit:.25,note:'Teacher candidates only. Review detections.'},
}

export function monitorUrl(mode,cut) {
  return '/pilot/detect?mode='+mode+'&threshold='+Math.round(cut*100)
}

