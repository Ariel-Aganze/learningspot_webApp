"""accounts.views: media views."""
from ._common import (  # noqa: F401
    AssignmentSubmission,
    CourseMaterial,
    JsonResponse,
    Paginator,
    Path,
    PaymentProof,
    datetime,
    is_admin,
    json,
    login_required,
    mimetypes,
    render,
    settings,
    user_passes_test,
)

import logging

logger = logging.getLogger(__name__)


@login_required
@user_passes_test(is_admin)
def media_management(request):
    """Admins: every uploaded file (on disk or in Cloudflare R2), largest first."""
    from elearning_platform.storage import list_media, uses_cloud_storage

    try:
        files_info = list_media()
    except Exception:
        logger.exception("Could not list media files")
        files_info = []
    total_size = sum(f['size'] for f in files_info)

    sort_by = request.GET.get('sort', 'size')
    if sort_by == 'size':
        files_info.sort(key=lambda x: x['size'], reverse=True)
    elif sort_by == 'name':
        files_info.sort(key=lambda x: x['name'].lower())
    elif sort_by == 'modified':
        files_info.sort(key=lambda x: x['modified'], reverse=True)
    elif sort_by == 'type':
        files_info.sort(key=lambda x: x['type'])

    file_type = request.GET.get('type', '')
    if file_type == 'images':
        files_info = [f for f in files_info if f['type'].startswith('image/')]
    elif file_type == 'documents':
        files_info = [f for f in files_info if f['type'].startswith('application/') or f['type'] == 'text/plain']
    elif file_type == 'videos':
        files_info = [f for f in files_info if f['type'].startswith('video/')]
    elif file_type == 'audio':
        files_info = [f for f in files_info if f['type'].startswith('audio/')]

    paginator = Paginator(files_info, 20)
    files = paginator.get_page(request.GET.get('page', 1))

    type_counts = {}
    for file_info in files_info:
        kind = file_info['type'].split('/')[0] if '/' in file_info['type'] else 'other'
        type_counts[kind] = type_counts.get(kind, 0) + 1

    return render(request, 'accounts/media_management.html', {
        'files': files,
        'total_files': len(files_info),
        'total_size': total_size,
        'total_size_mb': round(total_size / (1024 * 1024), 2),
        'total_size_gb': round(total_size / (1024 * 1024 * 1024), 2),
        'current_sort': sort_by,
        'current_type': file_type,
        'type_counts': type_counts,
        'cloud_storage': uses_cloud_storage(),
    })


@login_required
@user_passes_test(is_admin)
def delete_media_file(request):
    """AJAX: delete one media file."""
    from elearning_platform.storage import delete_media

    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': 'Invalid request method'})
    file_path = request.POST.get('file_path')
    if not file_path:
        return JsonResponse({'success': False, 'message': 'No file path provided'})
    try:
        size = delete_media(file_path)
    except Exception:
        logger.exception("Could not delete media file")
        return JsonResponse({'success': False, 'message': 'Error deleting the file'})
    if size is None:
        return JsonResponse({'success': False, 'message': 'File not found'})
    return JsonResponse({'success': True, 'message': 'File deleted successfully',
                         'freed_space': round(size / (1024 * 1024), 2)})


@login_required
@user_passes_test(is_admin)
def bulk_delete_media(request):
    """AJAX: delete several media files."""
    from elearning_platform.storage import delete_media

    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': 'Invalid request method'})
    try:
        file_paths = json.loads(request.body).get('file_paths', [])
    except (ValueError, AttributeError):
        return JsonResponse({'success': False, 'message': 'Invalid JSON data'})
    if not file_paths:
        return JsonResponse({'success': False, 'message': 'No files selected'})

    deleted_count, freed, errors = 0, 0, []
    for file_path in file_paths:
        try:
            size = delete_media(file_path)
        except Exception:
            logger.exception("Could not delete media file")
            errors.append(f"Error deleting {file_path}")
            continue
        if size is None:
            errors.append(f"File not found: {file_path}")
        else:
            deleted_count += 1
            freed += size
    return JsonResponse({'success': True, 'deleted_count': deleted_count,
                         'freed_space': round(freed / (1024 * 1024), 2), 'errors': errors})


@login_required
@user_passes_test(is_admin)
def cleanup_orphaned_files(request):
    """Find (and with confirm=true, delete) files no database row points at."""
    from elearning_platform.storage import delete_media, list_media, referenced_files

    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': 'Invalid request method'})
    referenced = referenced_files()
    orphaned = [f for f in list_media() if f['path'] not in referenced]

    if request.POST.get('confirm') == 'true':
        deleted_count, freed = 0, 0
        for f in orphaned:
            try:
                size = delete_media(f['path'])
            except Exception:
                logger.exception("Could not delete orphaned file")
                continue
            if size is not None:
                deleted_count += 1
                freed += size
        return JsonResponse({'success': True, 'deleted_count': deleted_count,
                             'freed_space': round(freed / (1024 * 1024), 2)})
    return JsonResponse({
        'success': True,
        'orphaned_count': len(orphaned),
        'orphaned_size': round(sum(f['size'] for f in orphaned) / (1024 * 1024), 2),
        'preview': [f['path'] for f in orphaned[:10]],
    })
