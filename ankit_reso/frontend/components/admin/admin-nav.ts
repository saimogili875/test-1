import {
  LayoutDashboard,
  GraduationCap,
  Calendar,
  HelpCircle,
  Clock,
  Users,
  Sliders,
  Activity,
  ShoppingBag,
  UserPlus,
  type LucideIcon,
} from 'lucide-react';

export interface AdminNavItem {
  label: string;
  href: string;
  icon: LucideIcon;
  /** Short description, shown in the command search */
  hint: string;
  /** Key in the overview payload used for a sidebar badge */
  badgeKey?: 'open_doubts_count';
}

export interface AdminNavGroup {
  title: string;
  items: AdminNavItem[];
}

export const adminNavGroups: AdminNavGroup[] = [
  {
    title: 'Admin Workspace',
    items: [
      { label: 'Dashboard', href: '/admin', icon: LayoutDashboard, hint: 'Platform overview and quick actions' },
      { label: 'Courses', href: '/admin/courses', icon: GraduationCap, hint: 'Courses overview, classes, modules, lectures, DPPs and short notes' },
      { label: 'Question Bank', href: '/admin/questions', icon: HelpCircle, hint: 'Upload questions, images, add to DPP or Exam' },
      { label: 'Exams', href: '/admin/tests', icon: Clock, hint: 'Create exams, set audience, time window, rank board and results' },
      { label: 'Schedule', href: '/admin/schedule', icon: Calendar, hint: 'Assign lectures, tests and DPPs to courses or students' },
      { label: 'Students', href: '/admin/students', icon: Users, hint: 'Students, manual enrollment, payments and progress' },
      { label: 'Activity', href: '/admin/activity', icon: Activity, hint: 'Student activity timelines, page visits, and engagement shortcuts' },
      { label: 'Book Buyers', href: '/admin/book-buyers', icon: ShoppingBag, hint: 'Book buyers export, class filters, and unified buyer profiles' },
      { label: 'Visitor Leads', href: '/admin/leads', icon: UserPlus, hint: 'Visitor popup leads, activity timelines, export and popup settings' },
      { label: 'Website', href: '/admin/home', icon: Sliders, hint: 'Home slides, banners, announcements, results and books' },
    ],
  },
];

export const allAdminNavItems: AdminNavItem[] = adminNavGroups.flatMap((g) => g.items);

export function isNavActive(pathname: string, href: string): boolean {
  return href === '/admin' ? pathname === '/admin' : pathname === href || pathname.startsWith(`${href}/`);
}

export function findNavItem(pathname: string): { item: AdminNavItem; group: string } | null {
  for (const group of adminNavGroups) {
    for (const item of group.items) {
      if (isNavActive(pathname, item.href)) return { item, group: group.title };
    }
  }
  return null;
}
