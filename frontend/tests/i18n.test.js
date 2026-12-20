import test from "node:test";
import assert from "node:assert/strict";
globalThis.document={documentElement:{lang:"en"}};
const {default:i18n,languages}=await import("../src/i18n.js");
test("all nine locale dictionaries include every English task and voice key",async()=>{
  const keys=Object.keys(i18n.getResourceBundle("en","translation"));
  for(const [code] of languages){
    await i18n.changeLanguage(code);
    const dict=i18n.getResourceBundle(code,"translation");
    for(const key of keys)assert.ok(dict[key],code+" missing "+key);
  }
});
