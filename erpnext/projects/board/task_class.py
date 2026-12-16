class BoardTask:
	def validate_parent_expected_end_date(self):
		"""A subtask may end after its parent: the parent keeps its estimate and the Project Board
		shows the difference as an overrun."""

	def validate_parent_project_dates(self):
		"""Project dates are its estimate too: a task may start or end outside them. The Project Board
		marks the project's start and end on the timeline and warns about tasks running past them."""
