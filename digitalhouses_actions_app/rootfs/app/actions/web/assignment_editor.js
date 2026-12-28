"use strict";
/* Product-owned assignment defaults and lossless merge. */
(() => {
  function initialData(operation,t) {
    if(operation==="position")return {position:Number.isInteger(t?.position)?t.position:50};
    if(operation==="hvac_mode")return {hvac_mode:t?.hvac_modes?.includes(t.state)?t.state:""};
    if(operation==="temperature")return {temperature:Number.isFinite(t?.temperature)?t.temperature:null,temperature_unit:t?.temperature_unit};
    if(operation==="volume")return {volume_pct:t?.volume_pct??null};
    return {};
  }
  function mergeAssignments(old, ids, items=[]) {
    const byId=new Map(old.map(a=>[a.entity_id,a]));
    return ids.map(id=>{
      if(byId.has(id))return byId.get(id);
      const t=items.find(t=>t.entity_id===id);
      const operation=/^(cover|climate|media_player)\./.test(id)?(t?.operations?.[0]||"toggle"):"toggle";
      return {entity_id:id,operation,data:initialData(operation,t)};
    });
  }
  globalThis.DHActionsAssignments={mergeAssignments,initialData};
})();
