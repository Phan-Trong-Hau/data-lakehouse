{{ lake_utils.scd2(ref('stg_enrollment_change'), 'enrollment_id',
   ['student_ref', 'course', 'term', 'status']) }}
