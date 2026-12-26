import React, { useState } from "react";
import {
  Check,
  Clock,
  IndianRupee,
  Leaf,
  LogOut,
  MapPin,
  ShieldAlert,
  SlidersHorizontal,
  User as UserIcon,
  X,
} from "lucide-react";
import { UserProfile } from "../types";

interface ProfileBarProps {
  activeProfile: UserProfile;
  onUpdateProfile: (updates: Partial<UserProfile>) => Promise<void>;
  onLogout: () => void;
}

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = ["veg", "jain", "eggetarian", "nonveg"];
const COMMON_ALLERGENS = [
  "peanut",
  "tree_nut",
  "dairy",
  "gluten",
  "soy",
  "shellfish",
  "egg",
];

export const ProfileBar: React.FC<ProfileBarProps> = ({
  activeProfile,
  onUpdateProfile,
  onLogout,
}) => {
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);

  const [draftCity, setDraftCity] = useState(activeProfile.city);
  const [draftAddress, setDraftAddress] = useState(activeProfile.address);
  const [draftDiet, setDraftDiet] = useState(activeProfile.diet);
  const [draftAllergens, setDraftAllergens] = useState<string[]>(activeProfile.allergens);
  const [draftBudget, setDraftBudget] = useState(String(activeProfile.budget));
  const [draftEta, setDraftEta] = useState(String(activeProfile.max_eta_minutes));

  const openEditor = () => {
    setDraftCity(activeProfile.city);
    setDraftAddress(activeProfile.address);
    setDraftDiet(activeProfile.diet);
    setDraftAllergens(activeProfile.allergens);
    setDraftBudget(String(activeProfile.budget));
    setDraftEta(String(activeProfile.max_eta_minutes));
    setEditing(true);
  };

  const toggleAllergen = (allergen: string) => {
    setDraftAllergens((prev) =>
      prev.includes(allergen) ? prev.filter((a) => a !== allergen) : [...prev, allergen]
    );
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await onUpdateProfile({
        city: draftCity,
        address: draftAddress,
        diet: draftDiet,
        allergens: draftAllergens,
        budget: Number(draftBudget) || 500,
        max_eta_minutes: Number(draftEta) || 45,
      });
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <header className="border-b border-slate-200 bg-white shadow-sm">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-orange-500 to-amber-500 text-white font-bold shadow-sm">
            TG
          </div>
          <div>
            <h1 className="text-base font-bold tracking-tight text-slate-900">
              Twiggy Genie
            </h1>
            <p className="text-xs text-slate-500">
              Personalized Food Discovery & Ordering
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-semibold text-slate-800">
            <UserIcon className="h-3.5 w-3.5 text-slate-500" />
            {activeProfile.name}
          </span>

          <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">
            <MapPin className="h-3.5 w-3.5 text-orange-500" />
            {activeProfile.city}
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 border border-emerald-200">
            <Leaf className="h-3.5 w-3.5" />
            {activeProfile.diet.toUpperCase()}
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700 border border-rose-200">
            <ShieldAlert className="h-3.5 w-3.5" />
            {activeProfile.allergens.length > 0
              ? `No ${activeProfile.allergens.join(", ")}`
              : "No allergies"}
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 border border-amber-200">
            <IndianRupee className="h-3.5 w-3.5" />
            Budget ₹{activeProfile.budget}
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2.5 py-1 text-xs font-medium text-sky-700 border border-sky-200">
            <Clock className="h-3.5 w-3.5" />
            ≤ {activeProfile.max_eta_minutes}m
          </span>

          <button
            type="button"
            onClick={() => (editing ? setEditing(false) : openEditor())}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 transition"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            {editing ? "Close" : "Profile"}
          </button>

          <button
            type="button"
            onClick={onLogout}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-600 hover:bg-rose-50 hover:text-rose-700 hover:border-rose-200 transition"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </div>

      {editing && (
        <div className="border-t border-slate-100 bg-slate-50/80 px-4 py-3">
          <div className="mx-auto flex max-w-7xl flex-wrap items-end gap-4">
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
                City
              </label>
              <select
                value={draftCity}
                onChange={(e) => setDraftCity(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
                Delivery Address
              </label>
              <input
                type="text"
                value={draftAddress}
                onChange={(e) => setDraftAddress(e.target.value)}
                className="w-56 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
                Diet
              </label>
              <select
                value={draftDiet}
                onChange={(e) => setDraftDiet(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
              >
                {DIETS.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
                Budget (₹)
              </label>
              <input
                type="number"
                min={100}
                step={50}
                value={draftBudget}
                onChange={(e) => setDraftBudget(e.target.value)}
                className="w-24 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
                Max ETA (m)
              </label>
              <input
                type="number"
                min={15}
                max={90}
                step={5}
                value={draftEta}
                onChange={(e) => setDraftEta(e.target.value)}
                className="w-20 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
              />
            </div>

            <div className="flex-1 min-w-[220px]">
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
                Allergens to Block
              </label>
              <div className="flex flex-wrap gap-1.5">
                {COMMON_ALLERGENS.map((allergen) => {
                  const active = draftAllergens.includes(allergen);
                  return (
                    <button
                      key={allergen}
                      type="button"
                      onClick={() => toggleAllergen(allergen)}
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium border transition ${
                        active
                          ? "bg-rose-600 text-white border-rose-600"
                          : "bg-white text-slate-600 border-slate-300 hover:bg-slate-100"
                      }`}
                    >
                      {allergen}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleSave}
                disabled={saving}
                className="inline-flex items-center gap-1 rounded-lg bg-orange-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-orange-700 disabled:opacity-50"
              >
                <Check className="h-3.5 w-3.5" />
                {saving ? "Saving..." : "Save"}
              </button>
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
              >
                <X className="h-3.5 w-3.5" />
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </header>
  );
};
