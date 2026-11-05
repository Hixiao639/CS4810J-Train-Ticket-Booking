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
const pages=[{id:"detail",route:"/items/:itemName",root:"detail"},{id:"new",route:"/items/new",root:"new"}];
const defaults={"item.name":"fallback"};
let fixture=false;
const initialPageData=(_page:string,data:object)=>fixture?{...data}:data;
'''+APP_SOURCE.split('export function App()')[0]+'''
assert.equal(routeMatch("/items/new")?.page.id,"new");
assert.deepEqual(routeData("/items/A%20B"),{"item.name":"A B"});
assert.equal(routeMatch("/items/a%2Fb")?.params.itemName,"a/b");
assert.equal(routeMatch("/items/%ZZ"),undefined);
fixture=true;assert.deepEqual(routeData("/items/example"),{});
'''
        with TemporaryDirectory() as d:
            path=Path(d)/'routes.ts';path.write_text(source)
            result=subprocess.run([node,'--experimental-strip-types',str(path)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
