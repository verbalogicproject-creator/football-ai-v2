import { Route, Routes } from "react-router-dom";
import { Chat } from "@/pages/Chat";

export function AppRoutes() {
  return (
    <Routes>
      {["/", "/chat", "/la-liga-chat"].map((path) => (
        <Route key={path} path={path} element={<Chat />} />
      ))}
    </Routes>
  );
}
