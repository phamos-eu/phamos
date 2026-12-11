# Copyright (c) 2025, Phamos and contributors
# For license information, please see license.txt

import re
import frappe
from frappe import _
from frappe.utils import nowdate, add_days, add_months, getdate, escape_html
from frappe.model.document import Document

# ID format: YYYY-Qx-#### (e.g. 2026-Q1-0001)
OKR_ID_PATTERN = re.compile(r"^\d{4}-Q[1-4]-\d{4}$")


def get_next_okr_id(target_date=None):
	"""
	Generate next OKR ID based on target_date: YYYY-Qx-####.
	Quarter from target_date (or today if None). Counter is per (year, quarter).
	"""
	from datetime import datetime
	dt = getdate(target_date) if target_date else getdate(nowdate())
	year = dt.year
	month = dt.month
	quarter = (month - 1) // 3 + 1
	prefix = f"{year}-Q{quarter}-"
	# Find max existing counter for this year-quarter
	existing = frappe.get_all(
		"OKR",
		filters={"name": ["like", prefix + "%"]},
		fields=["name"],
		order_by="name desc",
		limit=1,
	)
	if existing:
		try:
			# name is e.g. 2026-Q1-0003
			last_part = existing[0].name.split("-")[-1]
			next_num = int(last_part, 10) + 1
		except (IndexError, ValueError):
			next_num = 1
	else:
		next_num = 1
	return f"{prefix}{next_num:04d}"


class OKR(Document):
    def autoname(self):
        """Set name to YYYY-Qx-#### from target_date (only for new docs)."""
        if self.is_new() and not self.get("name"):
            self.name = get_next_okr_id(self.target_date)

    def validate(self):
        self.validate_okr_id_format()
        self.set_key_results()
        self.validate_measurables()
        self.validate_parent_links()
        self.validate_and_update_is_group()

    def set_key_results(self):
        """Every key result row links to the KR of the OKR's type, such as "Company KR" (#2309).

        An OKR without a type keeps the KRs of its rows.
        """
        kr = ensure_type_kr(self.okr_type)
        if not kr:
            return
        for row in self.measurables or []:
            row.metric_name = kr

    def relink_child_okrs(self):
        """Keep each child OKR's Parent KR on its row when rows are added, moved, removed or get another KR.

        Parent KR stores the KR name, with "||" and the row position when the KR is on several rows.
        """
        before = self.get_doc_before_save()
        if before:
            move_child_parent_krs(self.name, parent_kra_values_by_row(before), parent_kra_values_by_row(self))

    def validate_parent_links(self):
        """A new or changed parent must be due today or later, and of the same or a higher level.

        A parent that was valid when it was chosen stays valid after its date passes.
        """
        parent_changed = (
            self.is_new() or self.has_value_changed("parent_okr") or self.has_value_changed("parent_kra")
        )
        if self.parent_okr and (parent_changed or self.has_value_changed("okr_type")):
            problem = parent_okr_problem(self, self.parent_okr, check_dates=parent_changed)
            if problem:
                frappe.throw(problem, title=_("Parent OKR"))
        if self.parent_okr and self.parent_kra and parent_changed:
            if not parent_kr_is_open(self.parent_okr, self.parent_kra):
                frappe.throw(
                    _(
                        "Parent KR {0} is past its due date. Choose a key result that is due today or later."
                    ).format(frappe.bold(parse_parent_kra(self.parent_kra)[0])),
                    title=_("Parent KR"),
                )
        if not self.is_new() and self.has_value_changed("okr_type"):
            problem = self.child_level_problem()
            if problem:
                frappe.throw(problem, title=_("Child OKRs"))

    def child_level_problem(self):
        """The reason this OKR's type is too low for its child OKRs, or None."""
        levels = _okr_type_levels()
        own_level = levels.get(self.okr_type)
        if not own_level:
            return None
        children = frappe.get_all(
            "OKR", filters={"parent_okr": self.name}, fields=["name", "title", "okr_type"]
        )
        higher = [c for c in children if levels.get(c.okr_type) and levels.get(c.okr_type) < own_level]
        if not higher:
            return None
        names = ", ".join(frappe.bold(f"{c.name} ({c.title})") for c in higher)
        return _(
            "A {0} OKR cannot be the parent of these child OKRs of a higher level: {1}. "
            "Move them to another parent first, or choose a type of the same or a higher level."
        ).format(_(self.okr_type), names)

    def validate_okr_id_format(self):
        """Ensure ID (name) is in format yyyy-Q#-####. Allow legacy title-as-name for existing docs."""
        if not self.name:
            return
        if OKR_ID_PATTERN.match(self.name):
            return
        # Legacy: name that does not look like YYYY-Qx-... is old title-based; allow until migration
        if not self.is_new() and not re.match(r"^\d{4}-Q[1-4]-", self.name):
            return
        frappe.throw(frappe._("OKR ID must be in format YYYY-Q#-#### (e.g. 2026-Q1-0001)."))

    def validate_and_update_is_group(self):
        """Ensure parent OKR has is_group=1 when this OKR is linked as child."""
        if self.parent_okr:
            frappe.db.set_value("OKR", self.parent_okr, "is_group", 1, update_modified=False)

    def get_invalid_links(self, is_submittable=False):
        """Allow parent_kra with value 'metric_name||idx': don't let base validation overwrite it."""
        saved_parent_kra = None
        if self.get("parent_kra") and "||" in str(self.parent_kra):
            saved_parent_kra = self.parent_kra
        invalid_links, cancelled_links = super().get_invalid_links(is_submittable=is_submittable)
        if saved_parent_kra is not None:
            setattr(self, "parent_kra", saved_parent_kra)
        if not invalid_links:
            return invalid_links, cancelled_links
        filtered = []
        for item in invalid_links:
            fieldname, docname, msg = item
            if fieldname == "parent_kra" and docname and "||" in str(docname):
                kr_name, _ = parse_parent_kra(docname)
                if kr_name and frappe.db.exists("KR", kr_name):
                    continue
            filtered.append(item)
        return filtered, cancelled_links

    def before_save(self):
        self.update_measurable_targets()
        # Calculate and update progress based on measurables
        self.progress = self.calculate_progress()
        # Calculate OKR score (0.0-1.0)
        self.okr_score = self.calculate_okr_score()
        # Set next check-in date
        self.set_next_check_in()

    def on_update(self):
        self.relink_child_okrs()

    def after_save(self):
        self.update_parent_okr_progress()
        # Update parent OKR's measurables if this OKR is linked via parent_kra
        self.update_parent_measurable_progress()

    def on_trash(self):
        """Handle when OKR is deleted - update parent's is_group and measurable progress if needed"""
        if self.parent_okr:
            # Count children excluding this record (which is about to be deleted)
            remaining_children = frappe.db.count(
                "OKR",
                filters={"parent_okr": self.parent_okr, "name": ["!=", self.name]}
            )

            # If parent will have no children after this deletion, uncheck parent's is_group
            if remaining_children == 0:
                frappe.db.set_value("OKR", self.parent_okr, "is_group", 0, update_modified=False)

        # Update parent measurable progress if this OKR was linked via parent_kra
        if self.parent_okr and self.parent_kra:
            try:
                parent = frappe.get_doc("OKR", self.parent_okr)
                metric_name, idx = parse_parent_kra(self.parent_kra)
                if not metric_name:
                    metric_name = self.parent_kra
                for i, measurable in enumerate(parent.measurables or []):
                    if measurable.metric_name != metric_name:
                        continue
                    if idx is not None and i != idx:
                        continue
                    stored_kra = _stored_parent_kra_for_measurable(parent, measurable, i)
                    child_okrs_with_kra = frappe.get_all(
                        "OKR",
                        filters={
                            "parent_okr": self.parent_okr,
                            "parent_kra": stored_kra,
                            "name": ["!=", self.name]
                        },
                        fields=["name", "progress"]
                    )

                    if child_okrs_with_kra:
                        total_measurable_progress = 0
                        valid_measurable_count = 0
                        for child_okr in child_okrs_with_kra:
                            try:
                                child_doc = frappe.get_doc("OKR", child_okr.name)
                                if child_doc.measurables:
                                    for child_measurable in child_doc.measurables:
                                        if child_measurable.percent_complete is not None:
                                            total_measurable_progress += child_measurable.percent_complete
                                            valid_measurable_count += 1
                            except Exception as e:
                                frappe.log_error(f"Error getting child OKR measurables on delete: {str(e)}")
                        if valid_measurable_count > 0:
                            measurable.percent_complete = total_measurable_progress / valid_measurable_count
                        else:
                            measurable.percent_complete = 0
                    else:
                        if measurable.current_value is not None and measurable.committed_target is not None and measurable.baseline_value is not None:
                            baseline_to_target = measurable.committed_target - measurable.baseline_value
                            if baseline_to_target != 0:
                                progress = (measurable.current_value - measurable.baseline_value) / baseline_to_target
                                measurable.percent_complete = min(max(progress * 100, 0), 100)
                            else:
                                measurable.percent_complete = 100 if measurable.current_value >= measurable.committed_target else 0
                        else:
                            measurable.percent_complete = 0
                    break

                # Save parent to persist the measurable progress update
                parent.save()
            except Exception as e:
                frappe.log_error(f"Error updating parent measurable progress on delete: {str(e)}")

    def calculate_progress(self):
        """Calculate overall progress from measurables"""
        if not self.measurables:
            return 0

        total_percent = 0
        valid_measurables = 0

        for measurable in self.measurables:
            if measurable.percent_complete is not None:
                total_percent += measurable.percent_complete
                valid_measurables += 1

        if valid_measurables == 0:
            return 0

        return total_percent / valid_measurables

    def calculate_okr_score(self):
        """Calculate OKR score (0.0-1.0) based on KR achievement"""
        if not self.measurables:
            return 0.0

        total_score = 0
        valid_krs = 0

        for kr in self.measurables:
            if (kr.committed_target and kr.baseline_value and
                kr.current_value is not None):

                # Calculate progress from baseline to committed target
                baseline_to_target = kr.committed_target - kr.baseline_value
                if baseline_to_target == 0:
                    score = 1.0 if kr.current_value >= kr.committed_target else 0.0
                else:
                    progress = (kr.current_value - kr.baseline_value) / baseline_to_target
                    score = min(max(progress, 0.0), 1.0)  # Clamp between 0.0 and 1.0

                total_score += score
                valid_krs += 1

        if valid_krs == 0:
            return 0.0

        return total_score / valid_krs

    def validate_measurables(self):
        """Validate measurable data"""
        for measurable in self.measurables:
            if measurable.baseline_value == measurable.committed_target:
                frappe.throw(f"Baseline value cannot be equal to committed target for KR: {measurable.metric_name}")

            if measurable.stretch_target and measurable.stretch_target <= measurable.committed_target:
                frappe.throw(f"Stretch target must be higher than committed target for KR: {measurable.metric_name}")

    def get_parent_info(self):
        """Get parent information (KR or OKR)"""
        if self.parent_kra:
            metric_name, _ = parse_parent_kra(self.parent_kra)
            if not metric_name:
                return None
            try:
                return {
                    "type": "KR",
                    "name": metric_name,
                    "doctype": "KR",
                    "doc": frappe.get_doc("KR", metric_name)
                }
            except frappe.DoesNotExistError:
                return None
        elif self.parent_okr:
            try:
                return {
                    "type": "OKR",
                    "name": self.parent_okr,
                    "doctype": "OKR",
                    "doc": frappe.get_doc("OKR", self.parent_okr)
                }
            except frappe.DoesNotExistError:
                return None
        return None

    def _get_status_category(self, okr):
        """Get status category for an OKR based on progress and target date"""
        progress = okr.get('progress', 0) or 0
        target_date = okr.get('target_date')

        if not target_date:
            if progress >= 100:
                return 'completed'
            elif progress >= 70:
                return 'on_track'
            else:
                return 'at_risk'

        from frappe.utils import getdate, nowdate
        days_remaining = (getdate(target_date) - getdate(nowdate())).days

        if progress >= 100:
            return 'completed'
        elif days_remaining < 0:
            return 'overdue'
        elif days_remaining <= 7:
            if progress < 80:
                return 'at_risk'
            else:
                return 'on_track'
        elif progress < 60:
            return 'at_risk'
        else:
            return 'on_track'

    def validate_and_update_is_group(self):
        """Validate and auto-manage is_group field based on children and parent relationships"""
        # Step 1: Update parent OKR's is_group when this OKR is selected as child
        if self.parent_okr:
            parent_is_group = frappe.db.get_value("OKR", self.parent_okr, "is_group")

            if parent_is_group is None:
                frappe.throw(f"Parent OKR '{self.parent_okr}' does not exist")

            # Automatically set is_group = 1 on parent if not already set
            if not parent_is_group:
                frappe.db.set_value("OKR", self.parent_okr, "is_group", 1, update_modified=False)

        # Step 2: Update old parent's is_group if parent_okr was changed/removed
        if not self.is_new():
            doc_before_save = self.get_doc_before_save()
            if doc_before_save:
                old_parent_okr = doc_before_save.get("parent_okr") or ""
                current_parent_okr = self.get("parent_okr") or ""

                # If parent_okr was changed or removed (old had value, current is empty/None)
                if old_parent_okr and old_parent_okr != current_parent_okr:
                    # Count remaining children for old parent (excluding this record)
                    remaining_children = frappe.db.count(
                        "OKR",
                        filters={"parent_okr": old_parent_okr, "name": ["!=", self.name]}
                    )

                    # If old parent has no children left, uncheck is_group
                    if remaining_children == 0:
                        frappe.db.set_value("OKR", old_parent_okr, "is_group", 0, update_modified=False)

        # Step 3: Ensure this OKR's is_group is correct based on its children
        # Check if this OKR has any children (excluding self for new records)
        if self.is_new():
            child_count = 0  # New OKR can't have children yet
        else:
            child_count = frappe.db.count("OKR", filters={"parent_okr": self.name})

        # If OKR has children, ensure is_group = 1
        if child_count > 0:
            if not self.is_group:
                self.is_group = 1
        # If OKR has no children, is_group can be 0 (unchecked)
        # Since is_group is read-only, users can't manually change it


    def validate_okr_structure(self):
        """Validate OKR structure and hierarchy"""
        if self.okr_type == "Company" and self.parent_okr:
            frappe.throw("Company OKRs cannot have parent OKRs")

        if self.okr_type != "Company" and not self.parent_okr:
            frappe.msgprint("Consider linking this OKR to a Company OKR for better alignment")

    def update_measurable_targets(self):
        """Update measurable percent complete for all measurables"""
        for i, measurable in enumerate(self.measurables or []):
            if not self.name or not measurable.metric_name:
                continue
            stored_kra = _stored_parent_kra_for_measurable(self, measurable, i)
            child_okrs_with_kra = frappe.get_all(
                "OKR",
                filters={
                    "parent_okr": self.name,
                    "parent_kra": stored_kra
                },
                fields=["name"]
            )

            if child_okrs_with_kra:
                total_measurable_progress = 0
                valid_measurable_count = 0
                for child_okr in child_okrs_with_kra:
                    try:
                        child_doc = frappe.get_doc("OKR", child_okr.name)
                        if child_doc.measurables:
                            for child_measurable in child_doc.measurables:
                                if child_measurable.percent_complete is None:
                                    if child_measurable.current_value is not None and child_measurable.committed_target is not None and child_measurable.baseline_value is not None:
                                        baseline_to_target = child_measurable.committed_target - child_measurable.baseline_value
                                        if baseline_to_target != 0:
                                            progress = (child_measurable.current_value - child_measurable.baseline_value) / baseline_to_target
                                            child_measurable.percent_complete = min(max(progress * 100, 0), 100)
                                        else:
                                            child_measurable.percent_complete = 100 if child_measurable.current_value >= child_measurable.committed_target else 0
                                    else:
                                        child_measurable.percent_complete = 0
                                if child_measurable.percent_complete is not None:
                                    total_measurable_progress += child_measurable.percent_complete
                                    valid_measurable_count += 1
                    except Exception as e:
                        frappe.log_error(f"Error getting child OKR measurables for {child_okr.name}: {str(e)}")

                if valid_measurable_count > 0:
                    calculated_progress = round(total_measurable_progress / valid_measurable_count, 2)
                    measurable.percent_complete = calculated_progress
                    continue
                if measurable.percent_complete is None:
                    measurable.percent_complete = 0
                continue

            # No child OKRs linked (or OKR not saved yet), calculate from current_value as before
            if measurable.current_value is not None:
                if measurable.committed_target is not None and measurable.baseline_value is not None:
                    baseline_to_target = measurable.committed_target - measurable.baseline_value
                    if baseline_to_target != 0:
                        progress = (measurable.current_value - measurable.baseline_value) / baseline_to_target
                        measurable.percent_complete = min(max(progress * 100, 0), 100)
                    else:
                        # If baseline equals target, check if current value meets or exceeds target
                        measurable.percent_complete = 100 if measurable.current_value >= measurable.committed_target else 0
                else:
                    measurable.percent_complete = 0
            else:
                # If no current_value and no child OKRs, keep existing percent_complete or set to 0
                if measurable.percent_complete is None:
                    measurable.percent_complete = 0

    def set_next_check_in(self):
        """Set next check-in date based on frequency"""
        if not self.check_in_frequency:
            return

        if not self.last_check_in:
            self.last_check_in = nowdate()

        frequency_days = {
            "Weekly": 7,
            "Bi-weekly": 14,
            "Monthly": 30
        }

        days_to_add = frequency_days.get(self.check_in_frequency, 7)
        self.next_check_in = add_days(self.last_check_in, days_to_add)

    def update_parent_okr_progress(self):
        """Update parent progress if this is a child (OKR parent only, KR is read-only)"""
        # Only update if parent is OKR (KR is a standard doctype, we can't update it)
        if self.parent_okr:
            try:
                parent = frappe.get_doc("OKR", self.parent_okr)
                parent.progress = parent.calculate_progress()
                parent.okr_score = parent.calculate_okr_score()
                parent.save()
            except Exception as e:
                frappe.log_error(f"Error updating parent OKR progress: {str(e)}")

    def update_parent_measurable_progress(self):
        """Update parent OKR's measurable progress if this child OKR is linked via parent_kra"""
        if not self.parent_okr:
            return

        try:
            parent = frappe.get_doc("OKR", self.parent_okr)
            old_parent_kra = None

            # Check if parent_kra was changed
            if not self.is_new():
                doc_before_save = self.get_doc_before_save()
                if doc_before_save:
                    old_parent_kra = doc_before_save.get("parent_kra")

            # Update old parent_kra's measurable if it was changed/removed
            if old_parent_kra and old_parent_kra != self.parent_kra:
                self._update_measurable_for_kra(parent, old_parent_kra)

            # Update current parent_kra's measurable if it exists
            if self.parent_kra:
                self._update_measurable_for_kra(parent, self.parent_kra)

            # Recalculate all measurables to ensure they're up to date
            parent.update_measurable_targets()

            # Save parent to persist the measurable progress updates
            parent.save()
        except Exception as e:
            frappe.log_error(f"Error updating parent measurable progress: {str(e)}")

    def _update_measurable_for_kra(self, parent, kra_value):
        """Update parent measurable progress for this stored parent_kra (metric_name or metric_name||idx)."""
        metric_name, idx = parse_parent_kra(kra_value)
        if not metric_name:
            return
        for i, measurable in enumerate(parent.measurables or []):
            if measurable.metric_name != metric_name:
                continue
            if idx is not None and i != idx:
                continue
            stored_kra = _stored_parent_kra_for_measurable(parent, measurable, i)
            child_okrs_with_kra = frappe.get_all(
                "OKR",
                filters={
                    "parent_okr": self.parent_okr,
                    "parent_kra": stored_kra
                },
                fields=["name"]
            )

            if child_okrs_with_kra:
                total_measurable_progress = 0
                valid_measurable_count = 0
                for child_okr in child_okrs_with_kra:
                    try:
                        child_doc = frappe.get_doc("OKR", child_okr.name)
                        child_doc.update_measurable_targets()
                        if child_doc.measurables:
                            for child_measurable in child_doc.measurables:
                                if child_measurable.percent_complete is None:
                                    if child_measurable.current_value is not None and child_measurable.committed_target is not None and child_measurable.baseline_value is not None:
                                        baseline_to_target = child_measurable.committed_target - child_measurable.baseline_value
                                        if baseline_to_target != 0:
                                            progress = (child_measurable.current_value - child_measurable.baseline_value) / baseline_to_target
                                            child_measurable.percent_complete = min(max(progress * 100, 0), 100)
                                        else:
                                            child_measurable.percent_complete = 100 if child_measurable.current_value >= child_measurable.committed_target else 0
                                    else:
                                        child_measurable.percent_complete = 0
                                if child_measurable.percent_complete is not None:
                                    total_measurable_progress += child_measurable.percent_complete
                                    valid_measurable_count += 1
                    except Exception as e:
                        frappe.log_error(f"Error getting child OKR measurables for {child_okr.name}: {str(e)}")

                if valid_measurable_count > 0:
                    measurable.percent_complete = round(total_measurable_progress / valid_measurable_count, 2)
                else:
                    measurable.percent_complete = 0
            else:
                if measurable.current_value is not None and measurable.committed_target is not None and measurable.baseline_value is not None:
                    baseline_to_target = measurable.committed_target - measurable.baseline_value
                    if baseline_to_target != 0:
                        progress = (measurable.current_value - measurable.baseline_value) / baseline_to_target
                        measurable.percent_complete = min(max(progress * 100, 0), 100)
                    else:
                        measurable.percent_complete = 100 if measurable.current_value >= measurable.committed_target else 0
                else:
                    measurable.percent_complete = 0
            break

    def get_measurable_summary(self):
        """Get comprehensive summary of measurables with market-standard metrics"""
        if not self.measurables:
            return {
                "total": 0,
                "completed": 0,
                "in_progress": 0,
                "not_started": 0,
                "at_risk": 0,
                "on_track": 0,
                "ahead_of_schedule": 0,
                "average_progress": 0,
                "overdue_count": 0,
                "due_soon_count": 0,
                "progress_distribution": {
                    "excellent": 0,
                    "good": 0,
                    "fair": 0,
                    "poor": 0,
                    "critical": 0
                }
            }

        from frappe.utils import getdate, add_days, nowdate

        total = len(self.measurables)
        completed = 0
        in_progress = 0
        not_started = 0
        at_risk = 0
        on_track = 0
        ahead_of_schedule = 0
        total_progress = 0
        overdue_count = 0
        due_soon_count = 0

        # Distribution counters
        progress_dist = {"excellent": 0, "good": 0, "fair": 0, "poor": 0, "critical": 0}

        today = getdate(nowdate())

        for measurable in self.measurables:
            if measurable.percent_complete is None:
                not_started += 1
            elif measurable.percent_complete >= 100:
                completed += 1
            elif measurable.percent_complete > 0:
                in_progress += 1
            else:
                not_started += 1

            # Progress tracking
            if measurable.percent_complete is not None:
                total_progress += measurable.percent_complete

                # Progress distribution
                if measurable.percent_complete >= 90:
                    progress_dist["excellent"] += 1
                elif measurable.percent_complete >= 70:
                    progress_dist["good"] += 1
                elif measurable.percent_complete >= 50:
                    progress_dist["fair"] += 1
                elif measurable.percent_complete >= 30:
                    progress_dist["poor"] += 1
                else:
                    progress_dist["critical"] += 1

                if measurable.time_bound:
                    days_remaining = (getdate(measurable.time_bound) - today).days
                    progress_ratio = measurable.percent_complete / 100
                    if days_remaining < 0:
                        overdue_count += 1
                        at_risk += 1
                    elif days_remaining <= 7:
                        due_soon_count += 1
                        if progress_ratio < 0.8:
                            at_risk += 1
                        elif progress_ratio >= 1.0:
                            ahead_of_schedule += 1
                        else:
                            on_track += 1
                    else:
                        if progress_ratio < 0.6:
                            at_risk += 1
                        elif progress_ratio >= 1.0:
                            ahead_of_schedule += 1
                        else:
                            on_track += 1

        return {
            "total": total,
            "completed": completed,
            "in_progress": in_progress,
            "not_started": not_started,
            "at_risk": at_risk,
            "on_track": on_track,
            "ahead_of_schedule": ahead_of_schedule,
            "average_progress": round(total_progress / total, 1) if total > 0 else 0,
            "overdue_count": overdue_count,
            "due_soon_count": due_soon_count,
            "progress_distribution": progress_dist,
            "completion_rate": round((completed / total) * 100, 1) if total > 0 else 0,
            "risk_score": round((at_risk / total) * 100, 1) if total > 0 else 0,
            "overall_health": self._calculate_overall_health(progress_dist, overdue_count, total),
        }

    def _calculate_overall_health(self, progress_dist, overdue_count, total):
        """Overall health score (0-100): 60 % progress, 40 % timeline.

        Key results have no confidence any more (#2309); the OKR's own confidence comes from check-ins.
        """
        if total == 0:
            return round(self.progress or 0, 1)

        progress_score = (
            progress_dist["excellent"] * 100 +
            progress_dist["good"] * 80 +
            progress_dist["fair"] * 60 +
            progress_dist["poor"] * 40 +
            progress_dist["critical"] * 20
        ) / total
        timeline_score = max(0, 100 - (overdue_count / total) * 50)
        return round(progress_score * 0.6 + timeline_score * 0.4, 1)

    def get_okr_grade(self):
        """Get OKR grade based on score"""
        score = self.okr_score or 0.0
        if score >= 0.9:
            return "A"
        elif score >= 0.8:
            return "B"
        elif score >= 0.7:
            return "C"
        elif score >= 0.6:
            return "D"
        else:
            return "F"

@frappe.whitelist()
def ensure_parent_is_group(parent_okr):
    """Ensure parent OKR has is_group = 1, update if needed"""
    if not parent_okr:
        return {"updated": False}

    parent_is_group = frappe.db.get_value("OKR", parent_okr, "is_group")

    if parent_is_group is None:
        frappe.throw(f"Parent OKR '{parent_okr}' does not exist")

    if not parent_is_group:
        frappe.db.set_value("OKR", parent_okr, "is_group", 1, update_modified=False)
        frappe.db.commit()
        return {"updated": True, "parent_okr": parent_okr}

    return {"updated": False}

# Standalone functions below (not part of OKR class)

@frappe.whitelist()
def get_measurable_summary_static(okr_name):
    """Static method to get measurable summary for frontend"""
    doc = frappe.get_doc("OKR", okr_name)
    return doc.get_measurable_summary()

def parse_parent_kra(value):
    """
    Parse parent_kra stored value: "metric_name" or "metric_name||idx" for duplicate KRs.
    Returns (metric_name, idx or None).
    """
    if not value or not isinstance(value, str):
        return (None, None)
    parts = value.strip().split("||", 1)
    metric_name = parts[0].strip() if parts[0] else None
    idx = int(parts[1]) if len(parts) > 1 and parts[1].strip().isdigit() else None
    return (metric_name, idx)


def _stored_parent_kra_for_measurable(parent_doc, measurable, row_idx):
    """Value to store in parent_kra for this measurable row (unique when same KR has multiple titles)."""
    from collections import Counter
    names = [m.metric_name for m in (parent_doc.measurables or []) if m.metric_name]
    if Counter(names)[measurable.metric_name] > 1:
        return f"{measurable.metric_name}||{row_idx}"
    return measurable.metric_name


def _get_parent_kra_options_with_title(parent_okr, current=None):
    """
    Return the open measurables of the parent OKR. Each option: [value, description].
    When same KR appears multiple times (different titles), value = "metric_name||idx" so each is visible.
    A row is open when its due date (time_bound), or else the parent's target date, is today or later.
    The current value always stays, so an existing link is not cleared when its date passes.
    """
    if not parent_okr:
        return []
    try:
        parent_doc = frappe.get_doc("OKR", parent_okr)
        from collections import Counter
        names = [m.metric_name for m in (parent_doc.measurables or []) if m.metric_name]
        counts = Counter(names)
        out = []
        for idx, measurable in enumerate(parent_doc.measurables or []):
            if not measurable.metric_name:
                continue
            metric_name = measurable.metric_name
            kr_title = (getattr(measurable, "kr_title", None) or "").strip()
            description = f"{metric_name} — {kr_title}" if kr_title else metric_name
            # Unique value when same KR has multiple titles so duplicates show as separate options
            value = f"{metric_name}||{idx}" if counts[metric_name] > 1 else metric_name
            if value != current and not _is_open(measurable.time_bound or parent_doc.target_date):
                continue
            out.append([value, description])
        return out
    except frappe.DoesNotExistError:
        return []
    except Exception as e:
        frappe.log_error(f"Error getting parent KRA options: {str(e)}")
        return []


@frappe.whitelist()
def get_krs_from_parent_okr(parent_okr):
    """Get list of unique KR names from parent OKR's measurables (for filters)."""
    options = _get_parent_kra_options_with_title(parent_okr)
    seen = set()
    out = []
    for opt in options:
        name, _ = parse_parent_kra(opt[0])
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


@frappe.whitelist(methods=["POST"])
def get_parent_kr_options(parent_okr: str, current: str | None = None):
    """Options for Parent KR: the open measurables with title; value is unique (metric_name or metric_name||idx)."""
    options = _get_parent_kra_options_with_title(parent_okr, current)
    return [{"value": o[0], "label": o[1]} for o in options]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def parent_kra_link_query(doctype, txt, searchfield, start, page_len, filters):
    """
    Custom Link query for Parent KR: all measurables from parent OKR, with title.
    Uses unique value (metric_name||idx) when same KR has different titles so duplicates are visible.
    """
    parent_okr = (filters or {}).get("parent_okr")
    options = _get_parent_kra_options_with_title(parent_okr)
    if not options:
        return []
    txt = (txt or "").strip().lower()
    if txt:
        options = [o for o in options if txt in (o[0] + " " + (o[1] or "")).lower()]
    return options[start : start + page_len]

@frappe.whitelist()
def get_child_kra_progress(okr_name):
    """Get child KRA progress data for each measurable in the parent OKR"""
    if not okr_name:
        return []

    try:
        parent_doc = frappe.get_doc("OKR", okr_name)
        result = []

        for i, measurable in enumerate(parent_doc.measurables or []):
            if not measurable.metric_name:
                continue
            stored_kra = _stored_parent_kra_for_measurable(parent_doc, measurable, i)
            child_okrs = frappe.get_all(
                "OKR",
                filters={
                    "parent_okr": okr_name,
                    "parent_kra": stored_kra
                },
                fields=["name", "title", "progress"]
            )

            if child_okrs:
                # Get all measurables from child OKRs
                child_measurables = []
                total_progress = 0
                valid_count = 0

                for child_okr in child_okrs:
                    try:
                        child_doc = frappe.get_doc("OKR", child_okr.name)
                        if child_doc.measurables:
                            for child_measurable in child_doc.measurables:
                                # Calculate percent_complete if not set
                                if child_measurable.percent_complete is None:
                                    if child_measurable.current_value is not None:
                                        if child_measurable.committed_target is not None and child_measurable.baseline_value is not None:
                                            baseline_to_target = child_measurable.committed_target - child_measurable.baseline_value
                                            if baseline_to_target != 0:
                                                progress = (child_measurable.current_value - child_measurable.baseline_value) / baseline_to_target
                                                child_measurable.percent_complete = min(max(progress * 100, 0), 100)
                                            else:
                                                child_measurable.percent_complete = 100 if child_measurable.current_value >= child_measurable.committed_target else 0
                                        else:
                                            child_measurable.percent_complete = 0
                                    else:
                                        child_measurable.percent_complete = 0

                                if child_measurable.percent_complete is not None:
                                    child_measurables.append({
                                        "okr_name": child_okr.name,
                                        "okr_title": child_okr.title,
                                        "kr_name": child_measurable.metric_name or "N/A",
                                        "kr_title": getattr(child_measurable, 'kr_title', None) or child_measurable.metric_name or "N/A",
                                        "progress": round(child_measurable.percent_complete, 2),
                                        "current_value": child_measurable.current_value,
                                        "baseline_value": child_measurable.baseline_value,
                                        "committed_target": child_measurable.committed_target
                                    })
                                    total_progress += child_measurable.percent_complete
                                    valid_count += 1
                    except Exception as e:
                        frappe.log_error(f"Error getting child OKR {child_okr.name} measurables: {str(e)}")

                if valid_count > 0:
                    avg_progress = round(total_progress / valid_count, 2)
                    result.append({
                        "parent_kr_name": measurable.metric_name,
                        "parent_kr_title": getattr(measurable, 'kr_title', None) or measurable.metric_name,
                        "stored_parent_kra": stored_kra,
                        "child_okr_count": len(child_okrs),
                        "child_measurable_count": len(child_measurables),
                        "average_progress": avg_progress,
                        "child_measurables": child_measurables
                    })

        return result
    except Exception as e:
        frappe.log_error(f"Error getting child KRA progress: {str(e)}")
        return []


# OKR Progress section of the OKR form (#2309)
CADENCE_MONTHS = {"Monthly": 1, "Quarterly": 3, "Annual": 12}
BEHIND_MARGIN = 10  # percentage points below where progress should be today


@frappe.whitelist(methods=["GET"])
def get_okr_progress(okr: str) -> dict:
    """The key result rows of the OKR and its direct child OKRs, each with a status.

    A child OKR has the index of the row it feeds (its Parent KR) in "row", else None.
    """
    doc = frappe.get_doc("OKR", okr)
    doc.check_permission("read")
    months = CADENCE_MONTHS.get(doc.okr_cadence, 3)

    rows = []
    for row in doc.measurables or []:
        percent = row.percent_complete or 0
        due = row.time_bound or doc.target_date
        rows.append(
            {
                "title": row.kr_title or row.metric_name,
                "current": row.current_value or 0,
                "committed": row.committed_target or 0,
                "percent": percent,
                "date": due,
                "status": okr_progress_status(percent, due, months),
            }
        )

    children = frappe.get_list(
        "OKR",
        filters={"parent_okr": okr},
        fields=["name", "title", "progress", "target_date", "okr_type", "okr_cadence", "parent_kra"],
        order_by="creation asc",
    )
    for child in children:
        kr_row = _parent_kr_row(doc, child.parent_kra) if child.parent_kra else None
        child.row = doc.measurables.index(kr_row) if kr_row else None
        child.percent = child.progress or 0
        child.date = child.target_date
        child_months = CADENCE_MONTHS.get(child.okr_cadence, 3)
        child.status = okr_progress_status(child.percent, child.target_date, child_months)

    return {"rows": rows, "children": children}


def okr_progress_status(percent, due_date, months=3, today=None) -> str:
    """done, overdue, behind or on track.

    OKRs have no start date: the period starts one cadence (months) before the due date.
    Behind: more than BEHIND_MARGIN points below where progress should be today.
    """
    if (percent or 0) >= 100:
        return "done"
    if not due_date:
        return "on track"
    today = getdate(today or nowdate())
    due = getdate(due_date)
    if due < today:
        return "overdue"
    start = add_months(due, -months)
    span = (due - start).days or 1
    expected = min(max((today - start).days / span * 100, 0), 100)
    return "behind" if (percent or 0) + BEHIND_MARGIN < expected else "on track"


@frappe.whitelist()
def recalculate_measurable_progress(okr_name):
    """Recalculate measurable progress for an OKR (useful for refreshing on form load)"""
    try:
        if not okr_name:
            return False

        doc = frappe.get_doc("OKR", okr_name)
        doc.update_measurable_targets()
        doc.save()
        return True
    except Exception as e:
        frappe.log_error(f"Error recalculating measurable progress: {str(e)}")
        return False


@frappe.whitelist(methods=["POST"])
def check_in(okr: str, update: str, confidence_level: float, risk_status: str):
    """Record a check-in as a comment on the OKR and set its check-in date, confidence and risk.

    Progress is not set here: it is calculated from the KR rows when the OKR is saved.
    """
    doc = frappe.get_doc("OKR", okr)
    doc.check_permission("write")
    doc.add_comment(
        "Comment",
        frappe._("Check-in: confidence {0}%, risk {1}").format(f"{confidence_level:g}", frappe._(risk_status))
        + f"<br>{escape_html(update)}",
    )
    doc.last_check_in = nowdate()
    doc.confidence_level = confidence_level
    doc.risk_status = risk_status
    doc.save()


@frappe.whitelist()
def get_okr_type_options():
    """Fetch okr_type options from OKR Setting's child table."""
    setting = frappe.get_single("OKR Setting")
    return [row.okr_type for row in setting.okr_types]


# Parent rules (#2309): a parent is due today or later, and of the same or a higher level.
# Level 1 is the highest; it comes from the Level column of OKR Setting's OKR Types.


def _okr_type_levels():
    """{okr_type: level} from OKR Setting. A type without a level is not checked."""
    rows = frappe.get_all(
        "OKR Type",
        filters={"parenttype": "OKR Setting", "parent": "OKR Setting"},
        fields=["okr_type", "level"],
    )
    return {row.okr_type: row.level for row in rows if row.level}


def ensure_type_kr(okr_type: str | None) -> str | None:
    """The KR all key results of an OKR of this type link to, such as "Company KR"; made when missing.

    None when the type is not one of the OKR Types in OKR Setting.
    """
    if not okr_type or okr_type not in get_okr_type_options():
        return None
    name = f"{okr_type} KR"
    if not frappe.db.exists("KR", name):
        frappe.get_doc(
            {"doctype": "KR", "title": name, "description": _("Key results of {0} OKRs").format(_(okr_type))}
        ).insert(ignore_permissions=True)
    return name


def move_child_parent_krs(okr_name: str, old_values: dict[str, str], new_values: dict[str, str]) -> None:
    """Point the child OKRs of okr_name from each row's old Parent KR value to the row's new one.

    old_values and new_values are {row name: Parent KR value}, as parent_kra_values_by_row gives them.
    A child of a removed row loses its Parent KR, so it does not end up on another row.
    """
    moved = {
        value: new_values.get(row, "") for row, value in old_values.items() if new_values.get(row) != value
    }
    if not moved:
        return
    children = frappe.get_all(
        "OKR",
        filters={"parent_okr": okr_name, "parent_kra": ["in", list(moved)]},
        fields=["name", "parent_kra"],
    )
    for child in children:
        frappe.db.set_value("OKR", child.name, "parent_kra", moved[child.parent_kra], update_modified=False)


def parent_kra_values_by_row(okr_doc: Document) -> dict[str, str]:
    """{row name: the Parent KR value that points at this row} for an OKR's key result rows."""
    return {
        row.name: _stored_parent_kra_for_measurable(okr_doc, row, i)
        for i, row in enumerate(okr_doc.measurables or [])
        if row.metric_name
    }


def _is_open(due_date):
    return bool(due_date) and getdate(due_date) >= getdate(nowdate())


def _ancestors(okr_name):
    """okr_name and every OKR above it in the tree."""
    seen = set()
    current = okr_name
    while current and current not in seen:
        seen.add(current)
        current = frappe.db.get_value("OKR", current, "parent_okr")
    return seen


def _descendants(okr_name):
    """Every OKR below okr_name in the tree."""
    children = {}
    for row in frappe.get_all("OKR", fields=["name", "parent_okr"], filters={"parent_okr": ["is", "set"]}):
        children.setdefault(row.parent_okr, []).append(row.name)
    found = set()
    todo = list(children.get(okr_name, []))
    while todo:
        name = todo.pop()
        if name not in found:
            found.add(name)
            todo.extend(children.get(name, []))
    return found


def parent_okr_problem(child, parent_name, check_dates=True, levels=None):
    """The reason parent_name cannot be the parent OKR of child, or None when it can."""
    if child.name and parent_name == child.name:
        return _("An OKR cannot be its own parent.")
    parent = frappe.db.get_value("OKR", parent_name, ["target_date", "okr_type"], as_dict=True)
    if not parent:
        return _("Parent OKR {0} does not exist.").format(frappe.bold(parent_name))
    if check_dates and not _is_open(parent.target_date):
        return _(
            "Parent OKR {0} has no target date in the future. Choose an OKR that is due today or later."
        ).format(frappe.bold(parent_name))
    levels = _okr_type_levels() if levels is None else levels
    child_level, parent_level = levels.get(child.okr_type), levels.get(parent.okr_type)
    if child_level and parent_level and parent_level > child_level:
        return _(
            "A {0} OKR cannot be the parent of a {1} OKR. Choose a parent of the same or a higher level."
        ).format(_(parent.okr_type), _(child.okr_type))
    if child.name and child.name in _ancestors(parent_name):
        return _("Parent OKR {0} is below this OKR in the tree.").format(frappe.bold(parent_name))
    return None


def parent_kr_is_open(parent_okr, parent_kra):
    """True when the parent KR row is due today or later. A row without a due date uses the parent's target date."""
    parent = frappe.get_doc("OKR", parent_okr)
    row = _parent_kr_row(parent, parent_kra)
    if not row:
        return True
    return _is_open(row.time_bound or parent.target_date)


def _parent_kr_row(parent, parent_kra):
    """The key result row of the parent OKR that parent_kra points to, or None."""
    metric_name, idx = parse_parent_kra(parent_kra)
    for i, row in enumerate(parent.measurables or []):
        if row.metric_name == metric_name and (idx is None or i == idx):
            return row
    return None


@frappe.whitelist(methods=["GET"])
def get_parent_target_date(parent_okr: str, parent_kra: str | None = None) -> str | None:
    """Target Date for a child OKR: the Parent KR row's Target Date, else the Parent OKR's (#2309)."""
    parent = frappe.get_doc("OKR", parent_okr)
    parent.check_permission("read")
    row = _parent_kr_row(parent, parent_kra) if parent_kra else None
    return (row and row.time_bound) or parent.target_date


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def parent_okr_query(doctype: str, txt: str, searchfield: str, start: int, page_len: int, filters: dict):
    """Parent OKR dropdown: OKRs due today or later, of the same or a higher level, never the OKR itself or one below it."""
    filters = frappe.parse_json(filters) or {}
    okr = filters.get("okr") or ""
    own_level = None
    levels = _okr_type_levels()
    if filters.get("okr_type"):
        own_level = levels.get(filters.get("okr_type"))
    below = _descendants(okr) if okr else set()
    candidates = frappe.get_list(
        "OKR",
        filters={"target_date": [">=", nowdate()]},
        or_filters={"name": ["like", f"%{txt}%"], "title": ["like", f"%{txt}%"]},
        fields=["name", "title", "okr_type", "target_date"],
        order_by="target_date asc, name asc",
        limit_page_length=0,
    )
    out = []
    for okr_row in candidates:
        if okr_row.name == okr or okr_row.name in below:
            continue
        level = levels.get(okr_row.okr_type)
        if own_level and level and level > own_level:
            continue
        out.append(
            [
                okr_row.name,
                okr_row.title,
                f"{_(okr_row.okr_type or '')} · {frappe.format(okr_row.target_date, 'Date')}",
            ]
        )
    return out[int(start) : int(start) + int(page_len)]
