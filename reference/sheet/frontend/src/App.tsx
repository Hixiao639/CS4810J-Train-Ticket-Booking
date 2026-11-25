import { matchRoute, useLocation } from "./router";
import { Home } from "./Home";
import { NewWorkbook } from "./NewWorkbook";
import { Editor } from "./Editor";

export function App() {
  const { path } = useLocation();
  const editor = matchRoute("/workbooks/:id", path);
  if (editor) return <Editor key={editor.id} id={editor.id} />;
  if (path === "/new") return <NewWorkbook />;
  return <Home />;
}
