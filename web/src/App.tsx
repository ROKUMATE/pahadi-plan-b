import { Navigate, Route, Routes } from "react-router-dom";
import Shell from "./components/Shell";
import Dashboard from "./pages/Dashboard";
import Home from "./pages/Home";
import Setup from "./pages/Setup";

export default function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Home />} />
        <Route path="new" element={<Setup />} />
        <Route path="setup" element={<Navigate to="/new" replace />} />
        <Route path="trip/:id" element={<Dashboard />} />
        <Route path="*" element={<Home />} />
      </Route>
    </Routes>
  );
}
