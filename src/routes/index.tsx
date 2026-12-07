import { Route, Routes } from "react-router-dom";
import { Chat } from "@/pages/Chat";
import { Predictor } from "@/pages/Predictor";

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/predictor" element={<Predictor />} />
      {["/", "/chat", "/la-liga-chat"].map((path) => (
        <Route key={path} path={path} element={<Chat />} />
      ))}
    </Routes>
  );
}
