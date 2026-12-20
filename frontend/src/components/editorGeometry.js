export function pointInPolygon(x,y,ring) {
  if (!ring || ring.length<3) return false;
  let inside=false;
  for (let i=0,j=ring.length-1;i<ring.length;j=i++) {
    const a=ring[j],b=ring[i];
    const cross=(x-a.x)*(b.y-a.y)-(y-a.y)*(b.x-a.x);
    if (Math.abs(cross)<1e-7 && x>=Math.min(a.x,b.x)-1e-7 && x<=Math.max(a.x,b.x)+1e-7 && y>=Math.min(a.y,b.y)-1e-7 && y<=Math.max(a.y,b.y)+1e-7) return true;
    if ((a.y>y)!==(b.y>y) && x<(b.x-a.x)*(y-a.y)/(b.y-a.y)+a.x) inside=!inside;
  }
  return inside;
}
export function hitObjects(objects,x,y) {
  return objects.filter(o=>o.polygons_px.some(r=>pointInPolygon(x,y,r)))
    .sort((a,b)=>a.area_px-b.area_px || b.confidence-a.confidence || a.id.localeCompare(b.id));
}
export function imagePoint(clientX,clientY,rect,width,height) {
  if (!rect.width || !rect.height) return null;
  const x=(clientX-rect.left)*width/rect.width,y=(clientY-rect.top)*height/rect.height;
  return x>=0&&x<=width&&y>=0&&y<=height ? {x,y}:null;
}
export function toggleSelection(selected,object,confirmed) {
  const next=new Set(selected);
  if (next.has(object.id)) next.delete(object.id);
  else if (object.status==="removable" || (object.status==="confirm"&&confirmed.has(object.id))) next.add(object.id);
  return next;
}
export function selectAllRemovable(selected,objects) {
  return new Set([...selected,...objects.filter(o=>o.status==="removable").map(o=>o.id)]);
}
export function selectionManifest(scene,selected,confirmed) {
  const objects=scene.objects.filter(o=>selected.has(o.id)&&(o.status==="removable"||(o.status==="confirm"&&confirmed.has(o.id))));
  return {schema:"roomiq-editor-selection-v1",scene_id:scene.scene_id,image_sha256:scene.image_sha256,
    image_width:scene.width,image_height:scene.height,objects:objects.map(o=>({...o,user_confirmed:o.status==="confirm"&&confirmed.has(o.id)}))};
}
