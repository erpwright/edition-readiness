"""Warnings shown in the report. They name tables and operations, never values.

Database error texts are deliberately not forwarded: PostgreSQL error messages
can quote row values.
"""


class Notices:
    def __init__(self):
        self._messages = []
        self._timeouts = []
        self._unreadable = set()
        self._no_statistics = set()

    def add(self, message):
        if message not in self._messages:
            self._messages.append(message)

    def add_timeout(self, operation):
        if operation not in self._timeouts:
            self._timeouts.append(operation)

    def add_unreadable(self, table):
        self._unreadable.add(table)

    def add_no_statistics(self, table):
        self._no_statistics.add(table)

    @property
    def incomplete(self):
        """True when some figure could not be established at all."""
        return bool(self._unreadable or self._timeouts or self._no_statistics)

    def messages(self):
        result = list(self._messages)
        if self._unreadable:
            result.append(
                "No read access to %d table(s): %s. Figures that depend on them are missing, "
                "so the report is incomplete. Give the role SELECT on them and run the scan again."
                % (len(self._unreadable), ", ".join(sorted(self._unreadable)))
            )
        if self._timeouts:
            result.append(
                "Statement timeout reached for: %s. Planner estimates are used where possible; "
                "other figures are missing. A longer timeout may help." % "; ".join(self._timeouts)
            )
        if self._no_statistics:
            result.append(
                "No planner statistics for table(s) %s: they hold data, but its amount is "
                "unknown. Run the scan without count estimates, or have an administrator run "
                "ANALYZE first." % ", ".join(sorted(self._no_statistics))
            )
        return result
