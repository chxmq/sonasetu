import { Link, NavLink, Outlet, useLocation } from "react-router";
import type { Home, Me } from "../api";
import { useData } from "../hooks";
import { Icon, type IconName } from "./icons";
import { cx } from "./ui";

const NAV: { to: string; label: string; icon: IconName }[] = [
  { to: "/", label: "Home", icon: "home" },
  { to: "/orders", label: "Orders", icon: "orders" },
  { to: "/karigars", label: "Karigars", icon: "karigars" },
  { to: "/phone", label: "Karigar's phone", icon: "phone" },
  { to: "/challans", label: "Challans and CA", icon: "challan" },
];

function Brand({ small }: { small?: boolean }) {
  return (
    <Link to="/" className="block no-underline">
      <span className={cx("figure block text-leaf", small ? "text-[26px]" : "text-[34px]")}>SonaSetu</span>
      {!small && <span className="mt-1 block text-[14px] text-on-maroon-mute">Gold job-work ledger</span>}
    </Link>
  );
}

export function Shell({ me }: { me: Me }) {
  const demo = me.phone.startsWith("91555"); // the demo shop: every name and figure in it is made up
  const onHome = useLocation().pathname === "/"; // home has the two actions beside its board
  const home = useData<Home>("/api/home").data;
  const counts: Record<string, number | undefined> = {
    "/orders": home?.orders.filter((o) => o.status !== "done").length, "/karigars": home?.karigars.length,
  };
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr]">
      {/* laptop: the maroon rail */}
      <aside className="no-print sticky top-0 hidden h-dvh flex-col gap-7 bg-maroon px-5 py-7 text-on-maroon lg:flex">
        <Brand />
        {demo && <p className="-mt-3 rounded-lg border border-maroon-line px-3 py-2 text-[13px] text-on-maroon-mute">Demo shop. All names and figures are made up.</p>}
        <div className={cx("flex flex-col gap-2", onHome && "hidden")}>
          <Link to="/give" className="flex min-h-11 items-center justify-center gap-2 rounded-[10px] bg-porcelain font-semibold text-maroon no-underline transition-colors hover:bg-white">
            <Icon name="give" size={18} />Give gold
          </Link>
          <Link to="/take-back" className="flex min-h-11 items-center justify-center gap-2 rounded-[10px] border border-on-maroon-mute/50 font-semibold text-on-maroon no-underline transition-colors hover:bg-maroon-lift">
            <Icon name="take" size={18} />Take work back
          </Link>
        </div>
        <nav aria-label="Main" className="flex flex-col gap-1">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"} className={({ isActive }) => cx(
              "flex items-center gap-3 rounded-lg px-3.5 py-2.5 text-[16px] no-underline transition-colors duration-150",
              isActive ? "bg-maroon-lift font-semibold text-white" : "text-on-maroon hover:bg-maroon-lift/60")}>
              <Icon name={n.icon} size={19} className="opacity-85" /><span className="flex-1">{n.label}</span>
              {counts[n.to] ? <span className="text-sm font-semibold text-on-maroon-mute">{counts[n.to]}</span> : null}
            </NavLink>
          ))}
        </nav>
        <NavLink to="/shop" className={({ isActive }) => cx(
          "mt-auto block rounded-lg border-t border-maroon-line px-1 pt-4 text-sm no-underline", isActive ? "text-white" : "text-on-maroon-mute hover:text-white")}>
          <b className="block text-base font-semibold text-white">{me.name}</b>Shop details and log out
        </NavLink>
      </aside>

      {/* phone: a slim top bar and a bottom bar with Give gold in the middle */}
      <header className="no-print sticky top-0 z-20 flex items-center justify-between bg-maroon px-4 py-3 lg:hidden">
        <Brand small />
        <Link to="/shop" className="flex items-center gap-1.5 text-sm text-on-maroon no-underline" aria-label="Shop details">
          <Icon name="shop" size={20} /><span className="max-w-[9rem] truncate">{me.name}</span>
        </Link>
      </header>

      <main className="mx-auto w-full max-w-[1240px] px-4 pt-5 pb-28 sm:px-6 lg:px-10 lg:pt-8 lg:pb-12">
        {demo && <p className="no-print mb-4 text-[13px] text-ink-mute lg:hidden">Demo shop. All names and figures are made up.</p>}
        <Outlet />
      </main>

      <nav aria-label="Main" className="no-print fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 border-t border-line bg-card pb-[env(safe-area-inset-bottom)] lg:hidden">
        {[NAV[0], NAV[1]].map((n) => <Tab key={n.to} {...n} />)}
        <Link to="/give" className="-mt-5 flex flex-col items-center gap-1 text-[12px] font-semibold text-maroon no-underline">
          <span className="flex size-14 items-center justify-center rounded-full border-4 border-porcelain bg-maroon text-white shadow-board"><Icon name="give" size={24} /></span>
          Give gold
        </Link>
        <Tab {...NAV[2]} />
        <Tab to="/more" label="More" icon="more" />
      </nav>
    </div>
  );
}

function Tab({ to, label, icon }: { to: string; label: string; icon: IconName }) {
  return (
    <NavLink to={to} end={to === "/"} className={({ isActive }) => cx(
      "flex flex-col items-center gap-0.5 py-2.5 text-[12px] no-underline", isActive ? "font-semibold text-maroon" : "text-ink-mute")}>
      <Icon name={icon} size={22} />{label}
    </NavLink>
  );
}
