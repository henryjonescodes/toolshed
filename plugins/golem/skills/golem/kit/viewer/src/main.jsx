import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./style.css";

document.documentElement.dataset.theme = localStorage.getItem("golem.theme") || "dark";

createRoot(document.getElementById("root")).render(<App />);
