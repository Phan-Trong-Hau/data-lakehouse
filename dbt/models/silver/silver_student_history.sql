{{ lake_utils.scd2(ref('stg_student_change'), 'student_id',
   ['full_name', 'dob', 'phone', 'email', 'city', 'program', 'status']) }}
