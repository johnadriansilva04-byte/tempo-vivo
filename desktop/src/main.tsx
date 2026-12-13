import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import WallpaperApp from "./WallpaperApp";
import "./index.css";
import { TooltipProvider } from "@/components/ui/tooltip";

// Ensure dark mode is active for Winny's midnight navy theme
document.documentElement.classList.add("dark");

const isWallpaperLayer =
  new URLSearchParams(window.location.search).get("wallpaper") === "1";

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <TooltipProvider delayDuration={150}>
      {isWallpaperLayer ? <WallpaperApp /> : <App />}
    </TooltipProvider>
  </React.StrictMode>,
);
