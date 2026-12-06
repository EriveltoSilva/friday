import { createRoot } from "react-dom/client";
import Gate from "@/components/session/Gate";
import Stage from "@/components/stage/Stage";
import "./base.css";

createRoot(document.getElementById("root")!).render(
  <Gate>
    <Stage />
  </Gate>,
);
