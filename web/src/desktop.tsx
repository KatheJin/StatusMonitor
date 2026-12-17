import { createRoot } from "react-dom/client";
import { DesktopApp } from "./DesktopApp";
import "./desktop.css";
import "./review.css";
import theme from "../../desktop/theme.json";
for (const [role, color] of Object.entries(theme)) document.documentElement.style.setProperty("--"+role,color);
createRoot(document.getElementById("root")!).render(<DesktopApp />);
