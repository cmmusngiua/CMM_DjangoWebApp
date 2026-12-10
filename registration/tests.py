import secrets
from django.contrib import admin
from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from .admin import StudentAdmin
from .models import Student


class AdminAuthAndPermissionsTests(TestCase):
    """Verify Django Admin authentication, authorization, validation, and session behavior."""

    def setUp(self):
        self.superuser_password = secrets.token_urlsafe(16)
        self.staff_password = secrets.token_urlsafe(16)

        self.superuser = User.objects.create_superuser(
            username='test_admin',
            email='admin@example.com',
            password=self.superuser_password,
        )

        self.staff_user = User.objects.create_user(
            username='test_staff',
            email='staff@example.com',
            password=self.staff_password,
            is_active=True,
            is_staff=True,
            is_superuser=False,
        )

        self.student = Student.objects.create(
            student_name='Sample Student',
            program='BSIT',
            year_level=2,
            email='sample.student@example.com',
        )

        student_ct = ContentType.objects.get_for_model(Student)
        self.view_perm = Permission.objects.get(
            content_type=student_ct, codename='view_student'
        )
        self.add_perm = Permission.objects.get(
            content_type=student_ct, codename='add_student'
        )
        self.change_perm = Permission.objects.get(
            content_type=student_ct, codename='change_student'
        )
        self.delete_perm = Permission.objects.get(
            content_type=student_ct, codename='delete_student'
        )

    def _grant_student_records_permissions(self, target):
        perms = [self.view_perm, self.add_perm, self.change_perm]
        if isinstance(target, Group):
            target.permissions.set(perms)
        else:
            target.user_permissions.set(perms)

    def test_student_model_registered_and_customized_in_admin(self):
        self.assertIn(Student, admin.site._registry)
        registered_admin = admin.site._registry[Student]
        self.assertIsInstance(registered_admin, StudentAdmin)
        self.assertEqual(
            registered_admin.list_display,
            ('student_name', 'program', 'year_level', 'email'),
        )
        self.assertEqual(
            registered_admin.search_fields,
            ('student_name', 'email'),
        )
        self.assertEqual(
            registered_admin.list_filter,
            ('program', 'year_level'),
        )

    def test_superuser_has_full_admin_access(self):
        self.assertTrue(
            self.client.login(username='test_admin', password=self.superuser_password)
        )
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('admin:registration_student_changelist')).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse('admin:auth_user_changelist')).status_code,
            200,
        )
        # Superuser can search and filter without FieldError
        search_resp = self.client.get(
            reverse('admin:registration_student_changelist'),
            {'q': 'Sample', 'program': 'BSIT', 'year_level': '2'},
        )
        self.assertEqual(search_resp.status_code, 200)
        self.assertContains(search_resp, 'Sample Student')

        # Superuser can delete a student
        delete_url = reverse(
            'admin:registration_student_delete', args=[self.student.pk]
        )
        self.assertEqual(self.client.get(delete_url).status_code, 200)
        post_resp = self.client.post(delete_url, {'post': 'yes'})
        self.assertEqual(post_resp.status_code, 302)
        self.assertFalse(Student.objects.filter(pk=self.student.pk).exists())

    def test_inactive_staff_cannot_login_to_admin(self):
        self.staff_user.is_active = False
        self.staff_user.save()
        self.assertFalse(
            self.client.login(username='test_staff', password=self.staff_password)
        )

    def test_staff_without_permissions_cannot_access_student_model(self):
        self.assertTrue(
            self.client.login(username='test_staff', password=self.staff_password)
        )
        index_resp = self.client.get(reverse('admin:index'))
        self.assertEqual(index_resp.status_code, 200)
        self.assertNotContains(index_resp, 'Students')

        changelist_resp = self.client.get(
            reverse('admin:registration_student_changelist')
        )
        self.assertEqual(changelist_resp.status_code, 403)

    def test_staff_with_view_add_change_permissions_and_denied_delete(self):
        self._grant_student_records_permissions(self.staff_user)
        self.assertTrue(
            self.client.login(username='test_staff', password=self.staff_password)
        )

        # Student model visible on index
        index_resp = self.client.get(reverse('admin:index'))
        self.assertEqual(index_resp.status_code, 200)
        self.assertContains(index_resp, 'Students')

        # View permission works
        changelist_resp = self.client.get(
            reverse('admin:registration_student_changelist')
        )
        self.assertEqual(changelist_resp.status_code, 200)
        self.assertContains(changelist_resp, 'Sample Student')

        # Add permission works
        add_url = reverse('admin:registration_student_add')
        add_resp = self.client.post(
            add_url,
            {
                'student_name': 'Test Record',
                'program': 'BSCS',
                'year_level': 1,
                'email': 'test.record@example.com',
            },
        )
        self.assertEqual(add_resp.status_code, 302)
        created = Student.objects.get(student_name='Test Record')

        # Change permission works
        change_url = reverse(
            'admin:registration_student_change', args=[created.pk]
        )
        change_get = self.client.get(change_url)
        self.assertEqual(change_get.status_code, 200)
        self.assertNotContains(change_get, 'deletelink')

        change_post = self.client.post(
            change_url,
            {
                'student_name': 'Test Record Updated',
                'program': 'BSCS',
                'year_level': 2,
                'email': 'test.record@example.com',
            },
        )
        self.assertEqual(change_post.status_code, 302)
        created.refresh_from_db()
        self.assertEqual(created.student_name, 'Test Record Updated')
        self.assertEqual(created.year_level, 2)

        # Direct URL protection: Delete is denied (403 Forbidden)
        delete_url = reverse(
            'admin:registration_student_delete', args=[created.pk]
        )
        self.assertEqual(self.client.get(delete_url).status_code, 403)
        self.assertEqual(
            self.client.post(delete_url, {'post': 'yes'}).status_code, 403
        )
        self.assertTrue(Student.objects.filter(pk=created.pk).exists())

        # User management is denied (403 Forbidden)
        self.assertEqual(
            self.client.get(reverse('admin:auth_user_changelist')).status_code,
            403,
        )

    def test_group_permissions_inherited_by_staff_user(self):
        group = Group.objects.create(name='Student Records Staff')
        self._grant_student_records_permissions(group)
        self.staff_user.groups.add(group)

        self.assertTrue(
            self.client.login(username='test_staff', password=self.staff_password)
        )
        self.assertEqual(
            self.client.get(reverse('admin:registration_student_changelist')).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse('admin:registration_student_delete', args=[self.student.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('admin:auth_user_changelist')).status_code,
            403,
        )

    def test_admin_form_rejects_invalid_student_data(self):
        self._grant_student_records_permissions(self.staff_user)
        self.assertTrue(
            self.client.login(username='test_staff', password=self.staff_password)
        )

        initial_count = Student.objects.count()
        add_url = reverse('admin:registration_student_add')
        invalid_resp = self.client.post(
            add_url,
            {
                'student_name': 'Invalid Email Student',
                'program': 'BSIT',
                'year_level': 1,
                'email': 'not-a-valid-email',
            },
        )
        self.assertEqual(invalid_resp.status_code, 200)
        self.assertContains(invalid_resp, 'Enter a valid email address.')
        self.assertEqual(Student.objects.count(), initial_count)

    def test_session_persists_and_logout_requires_reauthentication(self):
        self._grant_student_records_permissions(self.staff_user)
        self.assertTrue(
            self.client.login(username='test_staff', password=self.staff_password)
        )

        # Authenticated session persists across requests
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('admin:registration_student_changelist')).status_code,
            200,
        )

        # Logout clears authenticated session
        logout_resp = self.client.post(reverse('admin:logout'))
        self.assertIn(logout_resp.status_code, (200, 302))

        # Protected Admin pages require authentication again
        post_logout_index = self.client.get(reverse('admin:index'))
        self.assertEqual(post_logout_index.status_code, 302)
        self.assertIn('/admin/login/', post_logout_index.url)

        post_logout_list = self.client.get(
            reverse('admin:registration_student_changelist')
        )
        self.assertEqual(post_logout_list.status_code, 302)
        self.assertIn('/admin/login/', post_logout_list.url)
