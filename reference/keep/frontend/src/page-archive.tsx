import type { UiPageProps } from "./ui-runtime";
import { Workspace } from "./workspace";

export function Page({ data }: UiPageProps) {
  return <Workspace data={data} view="archive" />;
}
