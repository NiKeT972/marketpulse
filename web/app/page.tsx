import Landing from "@/components/Landing";
import Today from "@/components/Today";
import { DEMO } from "@/lib/api";

/** The public demo opens on the project's front page; the private dashboard opens on Today. */
export default function Home() {
  return DEMO ? <Landing /> : <Today />;
}
