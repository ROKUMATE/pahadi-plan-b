import { Navigate, Route, Routes } from "react-router-dom";
import Shell from "./components/Shell";
import { lazy, Suspense } from "react";
import Home from "./pages/Home";

// Leaflet and the wizard load only when their page is opened.
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Setup = lazy(() => import("./pages/Setup"));

export default function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Home />} />
        <Route
          path="new"
          element={
            <Suspense fallback={null}>
              <Setup />
            </Suspense>
          }
        />
        <Route path="setup" element={<Navigate to="/new" replace />} />
        <Route
          path="trip/:id"
          element={
            <Suspense fallback={null}>
              <Dashboard />
            </Suspense>
          }
        />
        <Route path="*" element={<Home />} />
      </Route>
    </Routes>
  );
}
