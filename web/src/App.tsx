import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import Home from "./pages/Home";
import Setup from "./pages/Setup";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="setup" element={<Setup />} />
        <Route path="trip/:id" element={<Dashboard />} />
        <Route path="*" element={<Home />} />
      </Route>
    </Routes>
  );
}
