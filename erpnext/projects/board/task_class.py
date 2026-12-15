class BoardTask:
	def validate_parent_expected_end_date(self):
		"""A subtask may end after its parent: the parent keeps its estimate and the Project Board
		shows the difference as an overrun."""
