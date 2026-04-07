"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSidebar } from "../context/SidebarContext";
import {
  GridIcon,
  DollarLineIcon,
  PieChartIcon,
  TaskIcon,
} from "../icons/index";

type NavItem = {
  name: string;
  icon: React.ReactNode;
  path: string;
};

const navItems: NavItem[] = [
  {
    icon: <GridIcon />,
    name: "Dashboard",
    path: "/",
  },
  {
    icon: <DollarLineIcon />,
    name: "Signals",
    path: "/signals",
  },
  {
    icon: <PieChartIcon />,
    name: "Trades",
    path: "/trades",
  },
  {
    icon: <TaskIcon />,
    name: "Risk",
    path: "/risk",
  },
];

const AppSidebar: React.FC = () => {
  const { isExpanded, isMobileOpen, isHovered, setIsHovered } = useSidebar();
  const pathname = usePathname();

  const isActive = (path: string) => path === pathname;

  return (
    <aside
      className={`fixed mt-16 flex flex-col lg:mt-0 top-0 px-5 left-0 bg-gray-950/95 text-gray-100 h-screen transition-all duration-300 ease-in-out z-50 border-r border-white/10 backdrop-blur-xl
        ${
          isExpanded || isMobileOpen
            ? "w-[290px]"
            : isHovered
            ? "w-[290px]"
            : "w-[90px]"
        }
        ${isMobileOpen ? "translate-x-0" : "-translate-x-full"}
        lg:translate-x-0`}
      onMouseEnter={() => !isExpanded && setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
    >
      <div
        className={`py-8 flex ${
          !isExpanded && !isHovered ? "lg:justify-center" : "justify-start"
        }`}
      >
        <Link href="/" className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-brand-500/20 text-brand-400 ring-1 ring-brand-500/30">
            <span className="text-lg font-bold">A</span>
          </div>
          {(isExpanded || isHovered || isMobileOpen) && (
            <div>
              <p className="text-sm font-semibold tracking-[0.2em] text-white">
                ATLAS
              </p>
              <p className="text-xs text-gray-400">XAUUSD Trading Bot</p>
            </div>
          )}
        </Link>
      </div>

      <div className="flex flex-col overflow-y-auto duration-300 ease-linear no-scrollbar">
        <nav className="mb-6">
          <div className="mb-4 text-xs uppercase tracking-[0.24em] text-gray-500">
            {isExpanded || isHovered || isMobileOpen ? "Workspace" : "•"}
          </div>
          <ul className="flex flex-col gap-3">
            {navItems.map((item) => (
              <li key={item.name}>
                <Link
                  href={item.path}
                  className={`menu-item group ${
                    isActive(item.path) ? "menu-item-active" : "menu-item-inactive"
                  } ${
                    !isExpanded && !isHovered ? "lg:justify-center" : "lg:justify-start"
                  }`}
                >
                  <span
                    className={
                      isActive(item.path)
                        ? "menu-item-icon-active"
                        : "menu-item-icon-inactive"
                    }
                  >
                    {item.icon}
                  </span>
                  {(isExpanded || isHovered || isMobileOpen) && (
                    <span className="menu-item-text">{item.name}</span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        {(isExpanded || isHovered || isMobileOpen) && (
          <div className="mt-auto rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-sm text-gray-300">
            <p className="mb-2 font-semibold text-white">Mode</p>
            <p className="text-gray-400">Dark trading dashboard for local monitoring, signals, and risk control.</p>
          </div>
        )}
      </div>
    </aside>
  );
};

export default AppSidebar;
