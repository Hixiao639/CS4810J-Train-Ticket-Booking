"""Cross-layer route lowering and executable dynamic-route regression cases."""
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from infrastructure.stages.backend.runtime import register_source
from infrastructure.stages.frontend.triggers.runtime import sync_triggers, APP_SOURCE


class RouteLowering(unittest.TestCase):
    def test_openapi_parameter_is_identical_in_client_and_server(self):
        with TemporaryDirectory() as d:
            out=Path(d)
            apis={'read':{'signature':{'method':'GET','path':'/api/items/{itemId}'}}}
            server=register_source(apis,out)
            sync_triggers(out,{'pages':{},'elements':{},'bindings':{}},{'triggers':{}},{'apis':apis},[])
            self.assertIn('app.get("/api/items/:itemId"',server)
            self.assertIn('"path": "/api/items/:itemId"',(out/'frontend/src/ui-api.ts').read_text())
            self.assertEqual(apis['read']['signature']['path'],'/api/items/{itemId}')

    def test_dynamic_route_reload_and_static_route_priority(self):
        node=shutil.which('node')
        if not node:self.skipTest('Node required for runtime regression')
        source='''import assert from "node:assert/strict";
const pages=[{id:"detail",route:"/items/:itemName",root:"detail",variables:["item.name"]},{id:"new",route:"/items/new",root:"new",variables:[]},
  {id:"child",route:"/items/:itemName/parts/:partTitle",root:"child",variables:["part.item.name","part.title"]},
  {id:"scoped",route:"/parents/:parentItemName/parts/:partTitle",root:"scoped",variables:["parent.item.name","part.title"]}];
const defaults={"item.name":"fallback","part.item.name":"","part.title":"","parent.item.name":""};
let fixture=false;
const initialPageData=(_page:string,data:object)=>fixture?{...data}:data;
'''+APP_SOURCE.split('export function App()')[0]+'''
assert.equal(routeMatch("/items/new")?.page.id,"new");
assert.deepEqual(routeData("/items/A%20B"),{"item.name":"A B"});
assert.equal(routeMatch("/items/a%2Fb")?.params.itemName,"a/b");
assert.equal(routeMatch("/items/%ZZ"),undefined);
assert.deepEqual(routeData("/items/A/parts/B"),{"part.title":"B"});
assert.deepEqual(routeData("/parents/A/parts/B"),{"parent.item.name":"A","part.title":"B"});
fixture=true;assert.deepEqual(routeData("/items/example"),{});
'''
        with TemporaryDirectory() as d:
            path=Path(d)/'routes.ts';path.write_text(source)
            result=subprocess.run([node,'--experimental-strip-types',str(path)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_async_control_values_update_without_rewriting_unchanged_input(self):
        from infrastructure.stages.frontend.ui.runtime import UI_RUNTIME
        node=shutil.which('node')
        if not node:self.skipTest('Node required for runtime regression')
        helper=UI_RUNTIME.split('export function syncControlValues')[1].split('export interface UiApiRequest')[0]
        source="""import assert from "node:assert/strict";
class HTMLInputElement {
  constructor(id,type,value="",checked=false){this.id=id;this.type=type;this._value=value;this.checked=checked;this.writes=0;}
  getAttribute(){return this.id;}
  get value(){return this._value;}
  set value(value){this._value=value;this.writes++;}
}
class HTMLTextAreaElement extends HTMLInputElement {}
class HTMLSelectElement extends HTMLInputElement {}
"""+'function syncControlValues'+helper+"""
const name=new HTMLInputElement("name","text","old");
const description=new HTMLTextAreaElement("description","textarea","old body");
const checkbox=new HTMLInputElement("check","checkbox","",false);
const file=new HTMLInputElement("file","file","");
const root={querySelectorAll:()=>[name,description,checkbox,file]};
const bindings={name:["name"],description:["body"],check:["enabled"],file:["upload"]};
const values={name:"loaded",body:"loaded body",enabled:true,upload:"never assign"};
syncControlValues(root,bindings,values);
assert.equal(name.value,"loaded");assert.equal(description.value,"loaded body");assert.equal(checkbox.checked,true);assert.equal(file.value,"");
syncControlValues(root,bindings,values);assert.equal(name.writes,1);
syncControlValues(root,bindings,{...values,name:""});assert.equal(name.value,"");
"""
        with TemporaryDirectory() as d:
            path=Path(d)/'controls.ts';path.write_text(source)
            result=subprocess.run([node,'--experimental-strip-types',str(path)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_click_on_a_container_entry_reports_that_entry_not_the_whole_list(self):
        """A trigger on a list must receive the activated entry's text, not all entries.

        The page list owns the trigger that opens a page, and the container's own text is
        every title and excerpt concatenated. Reading it produced a page title with the
        body appended, which no page source could correct.
        """
        node=shutil.which('node')
        if not node: self.skipTest('Node required for runtime regression')
        capture=APP_SOURCE.split('const capture = ')[1].split('useEffect(() =>')[0]
        source='''import assert from "node:assert/strict";
class El {
  constructor(text,attributes={}){this.textContent=text;this.attributes=attributes;this.children=[];}
  getAttribute(name){return this.attributes[name]??null;}
  contains(other){return other===this||this.children.includes(other);}
}
globalThis.Element=El;
globalThis.HTMLInputElement=class extends El{};
globalThis.HTMLTextAreaElement=class extends El{};
globalThis.HTMLSelectElement=class extends El{};
globalThis.HTMLButtonElement=class extends El{};
// The deepest element inside the entry carries the trigger's test id; the walk from
// the click target up to the capture root collects it.
const list=new El("AlphaAlpha bodyBetaBeta body",{"data-testid":"list"});
const linkA=new El("Alpha",{"data-testid":"item-a"});const linkB=new El("Beta",{"data-testid":"item-b"});
linkA.parentElement=list;linkB.parentElement=list;list.parentElement=null;
list.children=[linkA,linkB];
const invoked=[];
const invoke=async(trigger,input)=>{invoked.push({source:trigger.source,value:input.value});};
const triggers=[{id:"TR-open",source:"list",event:"click"}];
let fixture=false,update=()=>{},syncInput=()=>{},report=()=>{};
const event=(target,kind="click")=>({target,currentTarget:null,preventDefault(){},nativeEvent:{}});
const capture = '''+capture+'''
capture("click",event(linkA));
setTimeout(()=>{
  assert.equal(invoked.length,1,"the list trigger fires for a click inside an entry");
  assert.equal(invoked[0].value,"Alpha","clicked entry, not the concatenated list");
  invoked.length=0;
  capture("click",event(list));
  setTimeout(()=>{
    assert.equal(invoked[0].value,"AlphaAlpha bodyBetaBeta body","clicking the container itself keeps its own text");
    console.log("ok");
  },0);
},0);
'''
        with TemporaryDirectory() as d:
            path=Path(d)/'capture.ts';path.write_text(source)
            result=subprocess.run([node,'--experimental-strip-types',str(path)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
